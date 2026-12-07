"""Transcription worker (TDD sections 2 and 6; backend/PROTOCOL.md).

Run by the server as `python -I -m hagig.worker` over stdin/stdout pipes. It
writes the ready line before importing any engine, loads the one engine its
first message names through a fixed table, then answers `transcribe`
requests. Stdout carries protocol frames only; nothing is logged.

Two kinds share this loop and its frames. A local worker gets `load` (a model
directory), runs under the network-denying Seatbelt profile in required mode
and never touches the network. A remote worker gets `load_remote` (endpoint,
model, key) and is the only Hagig process that sends audio off the machine,
in external mode only. Both answer `transcribe` through `Transcriber`.
"""

import importlib
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO, Protocol

from hagig.framing import (
    EXTERNAL_CODES,
    HEADER,
    KIND_JSON,
    KIND_PCM,
    LOAD_CODES,
    OFFLINE_ENV,
    PROTOCOL_VERSION,
    READY_LINE,
    EngineError,
    ProtocolError,
    decode_message,
    message_frame,
    parse_header,
)
from hagig.models import ModelError, verify_installation

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray


class Transcriber(Protocol):
    """What every engine, local or remote, does once it is ready."""

    def transcribe(
        self, audio: "NDArray[np.float32]", vocabulary: Sequence[str]
    ) -> str:
        """Transcribe mono 16 kHz float32 PCM, biased towards the vocabulary.

        Raises EngineError with a stable code, or anything else for
        `worker_failed`.
        """
        ...


class Engine(Transcriber, Protocol):
    """One in-tree local inference engine (TDD section 2)."""

    def load(self, model_dir: Path) -> None:
        """Load the model from a local directory, or raise ModelError."""
        ...


class RemoteEngine(Transcriber, Protocol):
    """An external speech-to-text API (opt-in external mode)."""

    def connect(self, base_url: str, model: str, api_key: str | None) -> None:
        """Remember where to send audio. Makes no request."""
        ...


# The closed set of engines; only the selected one is ever imported.
ENGINES: Mapping[str, Callable[[], Engine]] = {
    "qwen3-asr": lambda: importlib.import_module("hagig.engines.qwen3_asr").Engine(),
    "mlx-whisper": lambda: importlib.import_module(
        "hagig.engines.mlx_whisper"
    ).Engine(),
}
REMOTE_ENGINES: Mapping[str, Callable[[], RemoteEngine]] = {
    "openai-compatible": lambda: importlib.import_module(
        "hagig.engines.openai_compatible"
    ).Engine(),
}


class _Pipe:
    def __init__(self, stdin: BinaryIO, stdout: BinaryIO) -> None:
        self._in = stdin
        self._out = stdout

    def read_frame(self, allowed: frozenset[int]) -> tuple[int, bytes] | None:
        """The next frame, or None on EOF at a frame boundary (the exit request).

        Buffered binary reads block until `size` bytes or EOF, so a short read
        means EOF. `length` comes from a validated header.
        """
        header = self._in.read(HEADER.size)
        if not header:
            return None
        if len(header) != HEADER.size:
            raise ProtocolError()
        kind, length = parse_header(header, allowed=allowed)
        payload = self._in.read(length)
        if len(payload) != length:
            raise ProtocolError()
        return kind, payload

    def read_message(self, *types: str) -> dict[str, Any] | None:
        read = self.read_frame(frozenset({KIND_JSON}))
        if read is None:
            return None
        return decode_message(read[1], expected=frozenset(types))

    def send(self, message: dict[str, Any]) -> None:
        self._out.write(message_frame(message))
        self._out.flush()


def run(
    stdin: BinaryIO,
    stdout: BinaryIO,
    engines: Mapping[str, Callable[[], Engine]],
    verify: Callable[[Path], None] = verify_installation,
    remote_engines: Mapping[str, Callable[[], RemoteEngine]] = REMOTE_ENGINES,
) -> int:
    """Serve one worker lifetime. Returns the exit status.

    `verify` hashes the installation against its install record before any
    engine is constructed (`hagig.models.verify_installation`).
    """
    stdout.write(READY_LINE)
    stdout.flush()
    try:
        return _serve(_Pipe(stdin, stdout), engines, verify, remote_engines)
    except ProtocolError:
        return 1


def _serve(
    pipe: _Pipe,
    engines: Mapping[str, Callable[[], Engine]],
    verify: Callable[[Path], None],
    remote_engines: Mapping[str, Callable[[], RemoteEngine]],
) -> int:
    load = pipe.read_message("load", "load_remote")
    if load is None:
        return 0
    generation = load["generation"]

    def fail(code: str, request_id: str | None) -> int:
        pipe.send(
            {
                "type": "error",
                "generation": generation,
                "request_id": request_id,
                "code": code,
            }
        )
        return 1

    remote = load["type"] == "load_remote"
    table: Mapping[str, object] = remote_engines if remote else engines
    if load["version"] != PROTOCOL_VERSION or load["engine"] not in table:
        return fail("worker_failed", None)
    code = None
    engine: Transcriber
    try:
        if remote:
            remote_engine = remote_engines[load["engine"]]()
            remote_engine.connect(load["base_url"], load["model"], load["api_key"])
            engine = remote_engine
        else:
            verify(Path(load["model_dir"]))
            local_engine = engines[load["engine"]]()
            local_engine.load(Path(load["model_dir"]))
            engine = local_engine
    except ModelError as error:
        code = error.code if error.code in LOAD_CODES else "worker_failed"
    except Exception:
        code = "worker_failed"
    if code is not None:
        return fail(code, None)
    vocabulary = tuple(load["vocabulary"])
    pipe.send({"type": "loaded", "generation": generation})

    import numpy as np

    while True:
        request = pipe.read_message("transcribe")
        if request is None:
            return 0
        request_id = request["request_id"]
        if request["generation"] != generation:
            return fail("worker_failed", request_id)
        read = pipe.read_frame(frozenset({KIND_PCM}))
        if read is None or len(read[1]) != request["sample_count"] * 4:
            return fail("worker_failed", request_id)
        audio = np.frombuffer(read[1], dtype="<f4")
        failure = None
        try:
            text = engine.transcribe(audio, vocabulary)
            text.encode()
        except EngineError as error:
            failure = error.code if error.code in EXTERNAL_CODES else "worker_failed"
        except Exception:
            failure = "worker_failed"
        if failure is not None:
            return fail(failure, request_id)
        result = {
            "type": "result",
            "generation": generation,
            "request_id": request_id,
            "text": text,
        }
        try:
            pipe.send(result)
        except ProtocolError:
            # message_frame refused an envelope over the 64 KiB frame cap.
            return fail("result_too_large", request_id)


def main(engines: Mapping[str, Callable[[], Engine]] = ENGINES) -> None:
    os.environ.update(OFFLINE_ENV)
    # Keep the protocol stream to ourselves: anything else printed to fd 1
    # goes to stderr, which the server discards.
    protocol_out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    protocol_in = os.fdopen(os.dup(0), "rb")
    # Nothing else may read the protocol stream (a library prompt, `input()`).
    devnull = os.open(os.devnull, os.O_RDONLY)
    os.dup2(devnull, 0)
    os.close(devnull)
    sys.stdin = open(os.devnull)  # noqa: SIM115 - lives as long as the process
    raise SystemExit(run(protocol_in, protocol_out, engines))


if __name__ == "__main__":
    main()
