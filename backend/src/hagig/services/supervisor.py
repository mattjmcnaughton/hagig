"""Worker supervision (TDD sections 6-7; backend/PROTOCOL.md).

One worker process at a time, launched lazily with `asyncio.create_subprocess_exec`
and spoken to only over its stdin/stdout. Each launch gets a new generation, and
a reply is accepted only when its type, generation and request ID are exactly the
ones expected. Anything else, including a stray byte while idle, retires the
worker: close its stdin, wait 1 s, SIGTERM its process group, wait 1 s, SIGKILL,
and always reap. A successor is never launched before its predecessor is reaped.
Rejected worker bytes are never logged, returned or echoed, and the worker's
stderr is discarded. The supervisor logs its lifecycle instead: worker_launched
(mode, version = generation), worker_ready (version, duration_ms of launch and
load), worker_retired (stage = the reason code) and worker_exited (version,
exit_status).
"""

import asyncio
import contextlib
import os
import signal
from asyncio.subprocess import PIPE, Process
from collections.abc import Callable, Generator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import structlog

from hagig.build import LOCAL_ENGINES, REMOTE_ENGINE, included_engines
from hagig.config import NetworkIsolation
from hagig.framing import (
    EXTERNAL_CODES,
    HEADER,
    KIND_JSON,
    KIND_PCM,
    LOAD_CODES,
    PROTOCOL_VERSION,
    READY_LINE,
    ProtocolError,
    decode_message,
    message_frame,
    parse_header,
)
from hagig.launcher import Launcher
from hagig.manifest import Manifest
from hagig.models import ModelError, installed_model, model_present

log = structlog.get_logger()

_TRANSCRIBE_CODES = frozenset({"result_too_large"}) | EXTERNAL_CODES
_POLL_SECONDS = 0.01


class WorkerError(Exception):
    """A request failed in the worker path. `code` is a stable REST error code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class RemoteSettings:
    """External mode: where the remote worker sends audio (opt-in)."""

    provider: str
    base_url: str
    model: str
    # Reads the provider's key at each worker launch (`Keychain.read`), so a
    # replaced key takes effect without a restart. Never stored here.
    read_key: Callable[[str], str | None]


@dataclass(frozen=True)
class WorkerSettings:
    """Everything the supervisor needs, frozen at server startup."""

    launcher: Launcher
    mode: NetworkIsolation
    # The worker's whole environment (`launcher.worker_env`), not the server's.
    env: Mapping[str, str]
    models_root: Path
    # The configured model's tracked manifest (`hagig.manifest.load_manifest`);
    # None in external mode, which has no local model.
    manifest: Manifest | None
    vocabulary: tuple[str, ...]
    # Each step of the retirement escalation (TDD section 7).
    grace_seconds: float = 1.0
    # Set in external mode only: launch the remote worker instead.
    remote: RemoteSettings | None = None
    # The engines this installation carries (`hagig.build`).
    engines: frozenset[str] = field(default_factory=included_engines)


@dataclass(eq=False)
class _Worker:
    process: Process
    stdin: asyncio.StreamWriter
    stdout: asyncio.StreamReader
    generation: int
    retired: bool = False
    watch: "asyncio.Task[bytes] | None" = None


class Supervisor:
    def __init__(self, settings: WorkerSettings) -> None:
        self._settings = settings
        self._generation = 0
        self._worker: _Worker | None = None
        self._reaps: set[asyncio.Task[None]] = set()

    @property
    def running(self) -> bool:
        """A worker process is owned: starting, loading, warm, computing or reaping."""
        return self._worker is not None or bool(self._reaps)

    @property
    def reaping(self) -> bool:
        return bool(self._reaps)

    async def wait_reaped(self) -> None:
        """Wait until every retired worker has been reaped."""
        while self._reaps:
            await asyncio.wait(set(self._reaps))

    async def shutdown(self) -> None:
        if self._worker is not None:
            self._retire(self._worker, "shutdown")
        await self.wait_reaped()

    async def transcribe(self, request_id: str, audio: bytes | bytearray) -> str:
        """Run one request on the warm worker, launching one if needed.

        Raises WorkerError. Any failure or cancellation once a worker is in
        use retires it; callers wait with `wait_reaped` before answering.
        """
        await self.wait_reaped()
        worker = await self._take_warm() or await self._start()
        with self._retire_on_failure(worker):
            return await self._request(worker, request_id, audio)

    @contextlib.contextmanager
    def _retire_on_failure(self, worker: _Worker) -> Generator[None]:
        try:
            yield
        except WorkerError as failure:
            self._retire(worker, failure.code)
            raise
        except BaseException:
            self._retire(worker, "cancelled")
            raise

    async def _take_warm(self) -> _Worker | None:
        worker = self._worker
        if worker is None:
            return None
        watch, worker.watch = worker.watch, None
        if watch is not None:
            watch.cancel()
            # A StreamReader allows one waiter, so the watch must finish first.
            # Its callback has retired the worker if it saw a byte or EOF.
            try:
                await asyncio.wait({watch})
                # Output that arrived as the watch was cancelled stays unread.
                if watch.cancelled() and _output_pending(worker.stdout):
                    self._retire(worker, "worker_protocol")
            except asyncio.CancelledError:
                # Cancelled before the request reached the worker: it stays
                # warm and watched (asyncio delivers the cancellation once).
                await asyncio.wait({watch})
                if not worker.retired:
                    self._watch(worker)
                raise
        if worker.retired:
            await self.wait_reaped()
            return None
        return worker

    async def _start(self) -> _Worker:
        settings = self._settings
        if settings.remote is not None:
            return await self._start_remote(settings.remote)
        if not settings.engines & LOCAL_ENGINES or settings.manifest is None:
            raise WorkerError("engine_not_installed")
        # PROTOCOL.md order: missing, then isolation, then the cheap file
        # check (no hashing; the worker hashes every file at `load`).
        if not model_present(settings.models_root, settings.manifest.id):
            raise WorkerError("model_missing")
        argv = settings.launcher.argv(settings.mode)
        if argv is None:
            raise WorkerError("isolation_unavailable")
        model_dir, code = None, ""
        try:
            model_dir = installed_model(settings.models_root, settings.manifest)
        except ModelError as error:
            code = error.code
        if model_dir is None:
            raise WorkerError(code)
        load = {
            "type": "load",
            "version": PROTOCOL_VERSION,
            "engine": settings.manifest.engine,
            "model_dir": str(model_dir),
            "vocabulary": list(settings.vocabulary),
        }
        return await self._launch(argv, load, self._launch_failure)

    async def _start_remote(self, remote: RemoteSettings) -> _Worker:
        """External mode: no model, no Seatbelt profile, no fallback.

        The remote worker needs the network, so it never runs under the
        network-denying profile; local mode's isolation is untouched. The key
        is read here and travels only in the `load_remote` frame.
        """
        if REMOTE_ENGINE not in self._settings.engines:
            raise WorkerError("engine_not_installed")
        key = remote.read_key(remote.provider)
        if key is None and remote.provider != "custom":
            raise WorkerError("credential_unavailable")
        load = {
            "type": "load_remote",
            "version": PROTOCOL_VERSION,
            "engine": REMOTE_ENGINE,
            "base_url": remote.base_url,
            "model": remote.model,
            "api_key": key,
            "vocabulary": list(self._settings.vocabulary),
        }
        del key
        argv = list(self._settings.launcher.command)
        return await self._launch(argv, load, lambda: "worker_failed")

    async def _launch(
        self,
        argv: list[str],
        load: dict[str, Any],
        launch_failure: Callable[[], str],
    ) -> _Worker:
        settings = self._settings
        process = None
        with contextlib.suppress(OSError):
            process = await asyncio.create_subprocess_exec(
                *argv,
                stdin=PIPE,
                stdout=PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env=dict(settings.env),
                cwd="/",
                close_fds=True,
                start_new_session=True,
            )
        if process is None:
            raise WorkerError(launch_failure())
        assert process.stdin is not None and process.stdout is not None
        self._generation += 1
        worker = _Worker(process, process.stdin, process.stdout, self._generation)
        self._worker = worker
        mode = "external" if settings.remote is not None else settings.mode
        log.info("worker_launched", mode=mode, version=worker.generation)
        launched = asyncio.get_running_loop().time()
        with self._retire_on_failure(worker):
            await self._handshake(
                worker, {**load, "generation": worker.generation}, launch_failure
            )
        # Launch, ready line and `load`: the model's whole load time.
        loaded_ms = round((asyncio.get_running_loop().time() - launched) * 1000)
        log.info("worker_ready", version=worker.generation, duration_ms=loaded_ms)
        return worker

    def _launch_failure(self) -> str:
        # A refused Seatbelt policy looks like any other launch failure.
        if self._settings.mode == "required":
            return "isolation_unavailable"
        return "worker_failed"

    async def _handshake(
        self,
        worker: _Worker,
        load_message: dict[str, Any],
        launch_failure: Callable[[], str],
    ) -> None:
        launched = True
        try:
            ready = await worker.stdout.readexactly(len(READY_LINE))
        except asyncio.IncompleteReadError as error:
            # Exiting before (or partway through) the ready line is a launch
            # failure; any other bytes are a protocol failure.
            launched = not READY_LINE.startswith(error.partial)
            ready = b""
        if not launched:
            raise WorkerError(launch_failure())
        if ready != READY_LINE:
            raise WorkerError("worker_failed")
        load = None
        with contextlib.suppress(ProtocolError):
            load = message_frame(load_message)
        if load is None:
            # Configuration caps keep `load` under the frame cap; fail closed.
            raise WorkerError("worker_failed")
        await self._send(worker, load)
        reply = await self._reply(worker, None, frozenset({"loaded", "error"}))
        if reply["type"] == "error":
            code = reply["code"]
            raise WorkerError(code if code in LOAD_CODES else "worker_failed")

    async def _request(
        self, worker: _Worker, request_id: str, audio: bytes | bytearray
    ) -> str:
        message = {
            "type": "transcribe",
            "generation": worker.generation,
            "request_id": request_id,
            "sample_count": len(audio) // 4,
        }
        await self._send(
            worker, message_frame(message), HEADER.pack(KIND_PCM, len(audio)), audio
        )
        reply = await self._reply(worker, request_id, frozenset({"result", "error"}))
        if reply["type"] == "error":
            code = reply["code"]
            raise WorkerError(code if code in _TRANSCRIBE_CODES else "worker_failed")
        self._watch(worker)
        return reply["text"]

    async def _send(self, worker: _Worker, *parts: bytes | bytearray) -> None:
        for part in parts:
            worker.stdin.write(part)
        broken = False
        try:
            await worker.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            broken = True
        if broken:
            raise WorkerError("worker_failed")

    async def _reply(
        self, worker: _Worker, request_id: str | None, expected: frozenset[str]
    ) -> dict[str, Any]:
        reply = None
        with contextlib.suppress(asyncio.IncompleteReadError, ProtocolError):
            header = await worker.stdout.readexactly(HEADER.size)
            _kind, length = parse_header(header, allowed=frozenset({KIND_JSON}))
            payload = await worker.stdout.readexactly(length)
            reply = decode_message(payload, expected=expected)
        if (
            reply is None
            or reply["generation"] != worker.generation
            or reply.get("request_id") != request_id
        ):
            raise WorkerError("worker_failed")
        return reply

    def _watch(self, worker: _Worker) -> None:
        """While idle, any stdout byte or EOF retires the worker."""
        watch = asyncio.create_task(worker.stdout.read(1))
        worker.watch = watch

        def idle_output(task: "asyncio.Task[bytes]") -> None:
            if not task.cancelled():
                task.exception()  # retrieved, never logged
                self._retire(worker, "worker_protocol")

        watch.add_done_callback(idle_output)

    def _retire(self, worker: _Worker, stage: str) -> None:
        if worker.retired:
            return
        worker.retired = True
        if self._worker is worker:
            self._worker = None
        if worker.watch is not None:
            worker.watch.cancel()
            worker.watch = None
        log.info("worker_retired", stage=stage, version=worker.generation)
        task = asyncio.create_task(self._reap(worker))
        self._reaps.add(task)
        task.add_done_callback(self._reaps.discard)

    async def _reap(self, worker: _Worker) -> None:
        process = worker.process
        # Exit request: close stdin, dropping any audio still buffered for it.
        # A pipe already closed (the worker exited) must not be aborted again:
        # CPython's closed pipe transport raises, which would end the reap here.
        if not worker.stdin.transport.is_closing():
            worker.stdin.transport.abort()
        grace = self._settings.grace_seconds
        for sig in (signal.SIGTERM, signal.SIGKILL):
            if await _exited(process, grace):
                break
            # Group signals only while unreaped, so the group ID is still ours.
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, sig)
        while process.returncode is None:
            await asyncio.sleep(_POLL_SECONDS)
        # The process is gone, so its stdout ends after at most a pipe's worth.
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(_discard(worker.stdout), grace)
        log.info(
            "worker_exited", version=worker.generation, exit_status=process.returncode
        )


def _output_pending(stdout: asyncio.StreamReader) -> bool:
    """Buffered bytes or EOF that no reader has consumed.

    StreamReader has no public peek; `_buffer` and `_eof` are CPython's.
    """
    return bool(getattr(stdout, "_buffer", b"")) or bool(getattr(stdout, "_eof", False))


async def _exited(process: Process, timeout: float) -> bool:
    # Poll the reaped status rather than `wait()`, which also waits for the
    # pipes to close and could hang on a paused, unread stdout.
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while process.returncode is None and loop.time() < end:
        await asyncio.sleep(_POLL_SECONDS)
    return process.returncode is not None


async def _discard(stdout: asyncio.StreamReader) -> None:
    while await stdout.read(65_536):
        pass
