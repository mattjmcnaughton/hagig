"""The OpenAI-compatible engine against a loopback fake provider."""

import io
import wave

import numpy as np
import pytest

from hagig.engines.openai_compatible import Engine, classify, wav_bytes
from hagig.framing import EngineError
from tests.support.fake_provider import FakeProvider, closed_port_url

KEY = "sk-test-not-a-real-key-123"


@pytest.fixture
def provider():
    fake = FakeProvider()
    yield fake
    fake.close()


def engine_for(base_url, key=KEY, model="openai/whisper-large-v3-turbo"):
    engine = Engine()
    engine.connect(base_url, model, key)
    return engine


AUDIO = np.array([0.0, 0.5, -0.5, 1.0, -1.0, 0.25], dtype=np.float32)


def test_sends_openai_multipart_with_bearer_and_returns_text(provider):
    provider.reply = {"status": 200, "json": {"text": " Hello there.", "usage": {}}}
    text = engine_for(provider.base_url + "/").transcribe(AUDIO, [])
    # The text is passed through untouched; the server owns normalisation.
    assert text == " Hello there."
    [request] = provider.requests
    assert request["path"] == "/v1/audio/transcriptions"
    assert request["headers"]["authorization"] == f"Bearer {KEY}"
    fields = request["fields"]
    assert set(fields) == {"file", "model", "language", "response_format"}
    assert fields["model"] == b"openai/whisper-large-v3-turbo"
    assert (fields["language"], fields["response_format"]) == (b"en", b"json")
    # Decoded independently with the stdlib: 16-bit 16 kHz mono, full scale 32767.
    with wave.open(io.BytesIO(fields["file"])) as reader:
        assert (
            reader.getnchannels(),
            reader.getsampwidth(),
            reader.getframerate(),
        ) == (
            1,
            2,
            16000,
        )
        frames = np.frombuffer(reader.readframes(reader.getnframes()), "<i2")
    assert frames.tolist() == [0, 16384, -16384, 32767, -32767, 8192]


def test_prompt_is_sent_only_with_vocabulary(provider):
    engine_for(provider.base_url).transcribe(AUDIO, ["Hagig", "Ghostty"])
    assert provider.requests[0]["fields"]["prompt"] == b"Vocabulary: Hagig, Ghostty."


def test_keyless_custom_server_gets_no_authorization_header(provider):
    engine_for(provider.base_url, key=None).transcribe(AUDIO, [])
    assert "authorization" not in provider.requests[0]["headers"]


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "external_unauthorized"),
        (403, "external_unauthorized"),
        (400, "external_rejected"),
        (402, "external_rejected"),
        (429, "external_rejected"),
        (500, "external_failed"),
        (502, "external_failed"),
        (307, "external_failed"),
    ],
)
def test_http_failures_map_to_stable_codes(provider, status, code):
    provider.reply = {"status": status, "json": {"error": {"message": KEY}}}
    with pytest.raises(EngineError) as failure:
        engine_for(provider.base_url).transcribe(AUDIO, [])
    assert failure.value.code == code
    # Nothing from the response (which here even echoes the key) is kept.
    assert str(failure.value) == code
    assert failure.value.__cause__ is None and failure.value.__context__ is None


@pytest.mark.parametrize(
    "reply",
    [
        {"status": 200, "body": b"not json"},
        {"status": 200, "json": {"text": 5}},
        {"status": 200, "json": ["text"]},
        {"status": 200, "body": b'{"text":"' + b"a" * (1024 * 1024) + b'"}'},
    ],
    ids=["not json", "text not string", "not object", "oversized"],
)
def test_malformed_success_is_external_failed(provider, reply):
    provider.reply = reply
    with pytest.raises(EngineError) as failure:
        engine_for(provider.base_url).transcribe(AUDIO, [])
    assert failure.value.code == "external_failed"


def test_unreachable_host_is_external_unreachable():
    with pytest.raises(EngineError) as failure:
        engine_for(closed_port_url()).transcribe(AUDIO, [])
    assert failure.value.code == "external_unreachable"


def test_proxy_environment_is_ignored(provider, monkeypatch):
    # A proxy setting must not reroute audio and the key elsewhere.
    monkeypatch.setenv("HTTP_PROXY", closed_port_url())
    monkeypatch.setenv("ALL_PROXY", closed_port_url())
    assert engine_for(provider.base_url).transcribe(AUDIO, []) == "Fixture."


def test_classify_success_only_for_200():
    assert classify(200) is None
    assert classify(201) == "external_failed"


def test_wav_clips_out_of_range_samples():
    data = wav_bytes(np.array([2.0, -3.0], dtype=np.float32))
    with wave.open(io.BytesIO(data)) as reader:
        assert np.frombuffer(reader.readframes(2), "<i2").tolist() == [32767, -32767]
