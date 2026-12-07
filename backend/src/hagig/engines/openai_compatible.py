"""External transcription over the OpenAI-compatible API (opt-in external mode).

Imported only by a remote worker. One request per dictation: `POST
<base_url>/audio/transcriptions` as multipart/form-data with `file` (the
recording as 16-bit 16 kHz mono WAV, at most 9.6 MB for the 5-minute cap,
under the 25 MB both OpenAI and OpenRouter accept), `model`, `language=en`,
`response_format=json`, and `prompt` only when vocabulary was allowed to
leave the machine. The key goes in `Authorization: Bearer`; a keyless custom
server gets no header. httpx ignores proxy and netrc settings
(`trust_env=False`) and follows no redirects, so audio and the key reach only
the configured address.

Every failure is an EngineError with a stable code, raised outside its
`except` block: no URL, status text, response body or library message is
kept. Nothing is retried and nothing falls back to a local model.
"""

import io
import json
import wave
from collections.abc import Sequence
from typing import TYPE_CHECKING

import httpx

from hagig.engines import vocabulary_prompt
from hagig.framing import EngineError

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray

# Inside the server's 120 s computation deadline, so a slow provider is
# reported as unreachable rather than as the server's deadline.
TIMEOUT = httpx.Timeout(100.0, connect=10.0)
SAMPLE_RATE = 16_000
# Far above any transcript of five minutes; bounds what is read.
MAX_RESPONSE_BYTES = 1024 * 1024


class Engine:
    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        # `transport` lets tests reach an in-process fake; never set in use.
        self._transport = transport
        self._url = ""
        self._model = ""
        self._headers: dict[str, str] = {}

    def connect(self, base_url: str, model: str, api_key: str | None) -> None:
        self._url = f"{base_url.rstrip('/')}/audio/transcriptions"
        self._model = model
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    def transcribe(
        self, audio: "NDArray[np.float32]", vocabulary: Sequence[str]
    ) -> str:
        fields = {"model": self._model, "language": "en", "response_format": "json"}
        prompt = vocabulary_prompt(vocabulary)
        if prompt is not None:
            fields["prompt"] = prompt
        files = {"file": ("audio.wav", wav_bytes(audio), "audio/wav")}
        status, body = None, None
        try:
            with (
                httpx.Client(
                    trust_env=False,
                    follow_redirects=False,
                    timeout=TIMEOUT,
                    transport=self._transport,
                ) as client,
                client.stream(
                    "POST", self._url, data=fields, files=files, headers=self._headers
                ) as response,
            ):
                status = response.status_code
                body = _read(response)
        except httpx.HTTPError:
            pass
        if status is None:
            raise EngineError("external_unreachable")
        code = classify(status)
        if code is not None:
            raise EngineError(code)
        text = _text(body)
        if text is None:
            raise EngineError("external_failed")
        return text


def classify(status: int) -> str | None:
    """The stable code for an HTTP status, or None for success."""
    if status == 200:
        return None
    if status in (401, 403):
        return "external_unauthorized"
    if 400 <= status < 500:
        # Bad model, unsupported field, no credits (402), rate limit (429).
        return "external_rejected"
    # Redirects and 5xx.
    return "external_failed"


def _read(response: httpx.Response) -> bytes | None:
    body = bytearray()
    for chunk in response.iter_bytes():
        body += chunk
        if len(body) > MAX_RESPONSE_BYTES:
            return None
    return bytes(body)


def _text(body: bytes | None) -> str | None:
    if body is None:
        return None
    document = None
    try:
        document = json.loads(body)
    except ValueError:
        return None
    text = document.get("text") if isinstance(document, dict) else None
    return text if isinstance(text, str) else None


def wav_bytes(audio: "NDArray[np.float32]") -> bytes:
    """Canonical float PCM as a 16-bit mono WAV file (full scale -> 32767)."""
    import numpy as np

    samples = np.clip(audio, -1.0, 1.0)
    pcm = np.round(samples * 32767).astype("<i2").tobytes()
    out = io.BytesIO()
    with wave.open(out, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(SAMPLE_RATE)
        writer.writeframes(pcm)
    return out.getvalue()
