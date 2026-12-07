"""The single active request (TDD sections 6-7; backend/PROTOCOL.md).

One admitted request exists at a time, with no queue. It is reserved by
admission, claimed by its upload, then computed by the worker. Cancellation
(DELETE, upload disconnect, the upload-start or reservation deadline, stop)
invalidates it first; every terminal transition releases the audio and the slot
exactly once, after any worker the request retired has been reaped.
"""

import asyncio
import re
import secrets
from collections.abc import Awaitable, Callable, MutableMapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import structlog

from hagig.config import Config
from hagig.contract import (
    API_VERSION,
    CLIENT_WAIT_SECONDS,
    COMPUTATION_SECONDS,
    ERROR_STATUSES,
    MAX_AUDIO_BYTES,
    MAX_JSON_BYTES,
    RESERVATION_SECONDS,
    UPLOAD_START_SECONDS,
    encode_json,
)
from hagig.services.supervisor import Supervisor, WorkerError

log = structlog.get_logger()

AUDIO_TYPE = "application/octet-stream"

# Audio whose peak |sample| is below this is a muted or dead input, answered as
# no-speech without a worker. 10**(-60/20) = 0.001, -60 dBFS: far below
# conversational speech even from a distant or quiet microphone, so real speech
# is not rejected, and far above the exact zeros (or a few LSBs of dither) a
# muted device produces. It is not voice-activity detection: room noise from a
# live microphone sits well above it and still reaches the engine.
SILENCE_PEAK = 10 ** (-60 / 20)

# The prompt prefix the Qwen engine puts before the vocabulary (`Vocabulary: a, b.`).
_PROMPT_WORD = "vocabulary"

Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]

# Lifecycle events (fixed names; fields are stable codes and timings only):
# request_admitted; request_rejected (code, stage admission|upload);
# request_completed (stage speech|no_speech, duration_ms);
# request_cancelled and request_failed (code, stage, duration_ms). Durations
# run from admission. `disconnected` and `interrupted` are log-only codes.
_CANCEL_CODES = frozenset(
    {"cancelled", "server_stopping", "disconnected", "interrupted"}
)


class RequestError(Exception):
    """A request ended with a stable error code and its HTTP status."""

    def __init__(self, code: str, status: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.status = ERROR_STATUSES[code][0] if status is None else status


class DisconnectedError(Exception):
    """The upload connection closed; no response is delivered."""


@dataclass(frozen=True)
class Deadlines:
    """Server-enforced deadlines in seconds (PROTOCOL.md, Deadlines)."""

    upload_start: float = UPLOAD_START_SECONDS
    reservation: float = RESERVATION_SECONDS
    computation: float = COMPUTATION_SECONDS


@dataclass(eq=False)
class _Active:
    request_id: str
    cancelled: "asyncio.Future[RequestError]"
    upload_start_timer: asyncio.TimerHandle
    reservation_timer: asyncio.TimerHandle
    # The event loop's clock at admission, for durations.
    admitted: float
    claimed: bool = False


def new_token() -> str:
    """192 random bits in the request-ID alphabet `[A-Za-z0-9_-]`."""
    return secrets.token_urlsafe(24)


class RequestService:
    def __init__(
        self, config: Config, supervisor: Supervisor, deadlines: Deadlines
    ) -> None:
        self._config = config
        self._supervisor = supervisor
        self._deadlines = deadlines
        self._config_generation = new_token()
        self._active: _Active | None = None
        self._idle = asyncio.Event()
        self._idle.set()
        self._stopping = False
        self.stop_requested = asyncio.Event()

    @property
    def _busy(self) -> bool:
        return self._active is not None or self._supervisor.reaping

    def status(self) -> dict[str, Any]:
        """The content-free status object, in the contract's field order."""
        if self._stopping:
            raise RequestError("server_stopping")
        return {
            "api_version": API_VERSION,
            "state": "busy" if self._busy else "idle",
            "worker": "running" if self._supervisor.running else "absent",
            "network_isolation": self._config.inference.network_isolation,
            "config_generation": self._config_generation,
            "settings": {
                "editor_mode": self._config.editor.mode,
                "model_id": self._config.active_model,
                "language": "en",
            },
            # Additive (v1 clients ignore unknown fields): where audio goes.
            "transcription": self._transcription(),
            "audio": {"encoding": "f32le", "sample_rate_hz": 16000, "channels": 1},
            "limits": {
                "json_body_bytes": MAX_JSON_BYTES,
                "result_body_bytes": MAX_JSON_BYTES,
                "audio_bytes": MAX_AUDIO_BYTES,
            },
            # The contract's values, not any injected test deadlines.
            "deadlines": {
                "upload_start_seconds": UPLOAD_START_SECONDS,
                "reservation_seconds": RESERVATION_SECONDS,
                "computation_seconds": COMPUTATION_SECONDS,
                "client_wait_seconds": CLIENT_WAIT_SECONDS,
            },
        }

    def _transcription(self) -> dict[str, str]:
        if not self._config.external:
            return {"mode": "local"}
        return {"mode": "external", "provider": self._config.transcription.provider}

    def admit(self) -> dict[str, str]:
        refused = (
            "server_stopping" if self._stopping else "busy" if self._busy else None
        )
        if refused is not None:
            log.info("request_rejected", code=refused, stage="admission")
            raise RequestError(refused)
        loop = asyncio.get_running_loop()
        request_id = new_token()
        deadlines = self._deadlines
        active = _Active(
            request_id,
            loop.create_future(),
            # Claiming the upload cancels this timer, so it only ever releases
            # an unclaimed reservation.
            upload_start_timer=loop.call_later(
                deadlines.upload_start,
                lambda: self._end_unclaimed(
                    active, "deadline_exceeded", "upload_start"
                ),
            ),
            reservation_timer=loop.call_later(
                deadlines.reservation,
                lambda: self._invalidate(active, RequestError("deadline_exceeded")),
            ),
            admitted=loop.time(),
        )
        self._active = active
        self._idle.clear()
        log.info("request_admitted")
        return {
            "request_id": active.request_id,
            "config_generation": self._config_generation,
            "model_id": self._config.active_model,
        }

    def cancel(self, request_id: str) -> None:
        active = self._active
        if active is not None and active.request_id == request_id:
            self._invalidate(active, RequestError("cancelled"))

    def stop(self) -> None:
        self._stopping = True
        self.stop_requested.set()
        if self._active is not None:
            self._invalidate(self._active, RequestError("server_stopping"))

    async def drain(self) -> None:
        """After stop: wait for active work to answer, then reap the worker."""
        await self._idle.wait()
        await self._supervisor.shutdown()

    def _invalidate(self, active: _Active, failure: RequestError) -> None:
        if not active.claimed:
            # Nobody is uploading: the reservation simply ends.
            self._end_unclaimed(active, failure.code, "reserved")
        elif not active.cancelled.done():
            active.cancelled.set_result(failure)

    def _end_unclaimed(self, active: _Active, code: str, stage: str) -> None:
        if self._active is active:
            _log_end(active, code, stage)
        self._release(active)

    def _release(self, active: _Active) -> None:
        if self._active is not active:
            return
        self._active = None
        active.upload_start_timer.cancel()
        active.reservation_timer.cancel()
        self._idle.set()

    async def upload(
        self,
        request_id: str,
        content_type: str | None,
        content_length: int | None,
        receive: Receive,
    ) -> bytes:
        """Own the request through its upload connection; return the 200 body.

        Raises RequestError for a response, or DisconnectedError for none.
        """
        active = self._active
        if (
            self._stopping
            or active is None
            or active.request_id != request_id
            or active.claimed
        ):
            refused = "server_stopping" if self._stopping else "request_not_found"
            log.info("request_rejected", code=refused, stage="upload")
            raise RequestError(refused)
        active.claimed = True
        active.upload_start_timer.cancel()
        # What the log reports if this ends without a RequestError.
        code, stage = "interrupted", "upload"
        try:
            if content_type != AUDIO_TYPE:
                raise RequestError("invalid_request")
            if content_length is not None and content_length > MAX_AUDIO_BYTES:
                raise RequestError("invalid_audio", 413)
            audio, peak = await self._receive_audio(active, receive)
            # The reservation ends with the body; computation starts.
            active.reservation_timer.cancel()
            stage = "compute"
            body = await self._compute(active, audio, peak, receive)
            code, stage = None, "no_speech" if body == _NO_SPEECH else "speech"
            return body
        except RequestError as error:
            code = error.code
            raise
        except DisconnectedError:
            code = "disconnected"
            raise
        finally:
            await self._supervisor.wait_reaped()
            self._release(active)
            _log_end(active, code, stage)

    async def _receive_audio(
        self, active: _Active, receive: Receive
    ) -> tuple[bytearray, float]:
        validator = AudioValidator()
        while True:
            message = await _first(active.cancelled, asyncio.ensure_future(receive()))
            if message["type"] != "http.request":
                raise DisconnectedError()
            validator.feed(message.get("body", b""))
            if not message.get("more_body", False):
                return validator.finish(), validator.peak

    async def _transcribe(self, request_id: str, audio: bytearray, peak: float) -> str:
        # Silent audio never reaches the worker: none is launched, so the model
        # and isolation checks (which run per launch) do not apply, as for any
        # request a warm worker serves.
        if is_silent(peak):
            return ""
        return await self._supervisor.transcribe(request_id, audio)

    async def _compute(
        self, active: _Active, audio: bytearray, peak: float, receive: Receive
    ) -> bytes:
        work = asyncio.ensure_future(self._transcribe(active.request_id, audio, peak))
        del audio
        # After the body, receive() only returns when the client disconnects.
        disconnect = asyncio.ensure_future(receive())
        try:
            done, _ = await asyncio.wait(
                {work, disconnect, active.cancelled},
                timeout=self._deadlines.computation,
                return_when=asyncio.FIRST_COMPLETED,
            )
            # Invalidation wins over a result that arrived with it.
            if active.cancelled.done():
                raise active.cancelled.result()
            if disconnect in done:
                raise DisconnectedError()
            if work not in done:
                raise RequestError("deadline_exceeded")
            try:
                text = work.result()
            except WorkerError as failure:
                raise RequestError(failure.code) from None
            # The only changes to the worker's text (PROTOCOL.md, Result text).
            terms = self._config.sent_vocabulary
            if text.isspace() or echoes_vocabulary(text, terms):
                text = ""
            return result_body(text)
        finally:
            for task in (work, disconnect):
                task.cancel()
            # Let a cancelled transcription retire its worker before reaping.
            await asyncio.wait({work, disconnect})


def _log_end(active: _Active, code: str | None, stage: str) -> None:
    duration_ms = round((asyncio.get_running_loop().time() - active.admitted) * 1000)
    if code is None:
        log.info("request_completed", stage=stage, duration_ms=duration_ms)
        return
    event = "request_cancelled" if code in _CANCEL_CODES else "request_failed"
    log.info(event, code=code, stage=stage, duration_ms=duration_ms)


async def _first(
    cancelled: "asyncio.Future[RequestError]", task: asyncio.Future
) -> Any:
    try:
        await asyncio.wait({cancelled, task}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        if not task.done():
            task.cancel()
    if cancelled.done():
        raise cancelled.result()
    return task.result()


def is_silent(peak: float) -> bool:
    """Whether the audio's peak |sample| is below the no-signal floor."""
    return peak < SILENCE_PEAK


def echoes_vocabulary(text: str, terms: Sequence[str]) -> bool:
    """Whether `text` is just the vocabulary terms, in order, read back.

    Compared as case-folded alphanumeric words, so case, punctuation and
    whitespace do not matter, with or without the prompt's leading
    "Vocabulary". Nothing else matches: not a prefix, a reordering or the terms
    inside a longer text. With no vocabulary this is always False.
    """
    expected = [word for term in terms for word in _words(term)]
    if not expected:
        return False
    return _words(text) in (expected, [_PROMPT_WORD, *expected])


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold())


def result_body(text: str) -> bytes:
    """The serialized `{"text": ...}` response; it must fit 64 KiB, untruncated."""
    body = encode_json({"text": text})
    if len(body) > MAX_JSON_BYTES:
        raise RequestError("result_too_large")
    return body


_NO_SPEECH = result_body("")


class AudioValidator:
    """Validates canonical f32le audio as it arrives, across any chunking."""

    def __init__(self) -> None:
        self._audio = bytearray()
        # Largest |sample| so far, from the same pass that validates them.
        self.peak = 0.0

    def feed(self, chunk: bytes) -> None:
        # Bytes are judged in stream order: samples before the cap are checked
        # first, so a bad sample wins over a later byte past the cap.
        room = MAX_AUDIO_BYTES - len(self._audio)
        over_cap = len(chunk) > room
        # Samples before `start` are checked; an incomplete trailing sample
        # waits for the next chunk.
        start = len(self._audio) - len(self._audio) % 4
        self._audio += chunk[:room] if over_cap else chunk
        end = len(self._audio) - len(self._audio) % 4
        if end > start:
            # Slicing copies, so no buffer export pins the growing bytearray.
            samples = np.frombuffer(self._audio[start:end], dtype="<f4")
            peak = float(np.abs(samples).max())
            # NaN and infinity fail the comparison too (NaN propagates through max).
            if not peak <= 1:
                raise RequestError("invalid_audio")
            self.peak = max(self.peak, peak)
        if over_cap:
            raise RequestError("invalid_audio", 413)

    def finish(self) -> bytearray:
        if not self._audio or len(self._audio) % 4:
            raise RequestError("invalid_audio")
        return self._audio
