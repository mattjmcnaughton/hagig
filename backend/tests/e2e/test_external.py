"""External mode end to end: the real server launches the real remote engine
(inside the test worker process) against a loopback OpenAI-compatible fake.

Shows what leaves the process tree and when; not provider behaviour, which
`tests/live/` checks against OpenRouter on demand.
"""

import io
import json
import struct
import wave

import numpy as np
import pytest

from tests.support.fake_provider import FakeProvider
from tests.support.harness import VOCABULARY

KEY = "sk-SENTINEL-fixture-key-0123456789"
SPEECH = struct.pack("<4f", 0.0, 0.5, -0.25, 0.125)
SILENCE = bytes(4 * 1600)


@pytest.fixture
def provider():
    fake = FakeProvider()
    yield fake
    fake.close()


def start(home, provider, *, send_vocabulary=False, isolation=None, key=KEY):
    home.write_external_config(
        base_url=provider.base_url, send_vocabulary=send_vocabulary
    )
    if isolation is not None:
        with open(home.config_path, "a") as config:
            config.write(f'[inference]\nnetwork_isolation = "{isolation}"\n')
    options = {} if key is None else {"api_key": key}
    home.start_server(**options)


def test_dictation_goes_only_to_the_configured_provider(home, provider):
    # Required isolation is unavailable on Linux, yet external mode works: the
    # remote worker never runs under the network-denying profile.
    start(home, provider, isolation="required")
    status = home.status()
    assert status["transcription"] == {"mode": "external", "provider": "custom"}
    assert status["settings"]["model_id"] == "fixture-stt"
    provider.reply = {"status": 200, "json": {"text": "Remote text."}}
    response = home.transcribe(SPEECH)
    assert (response.status_code, response.json()) == (200, {"text": "Remote text."})

    [request] = provider.requests
    assert request["headers"]["authorization"] == f"Bearer {KEY}"
    # Vocabulary stays on the machine unless separately allowed.
    assert "prompt" not in request["fields"]
    with wave.open(io.BytesIO(request["fields"]["file"])) as reader:
        sent = np.frombuffer(reader.readframes(reader.getnframes()), "<i2")
    expected = np.round(np.frombuffer(SPEECH, "<f4") * 32767).astype("<i2")
    assert sent.tolist() == expected.tolist()

    # No local model was needed, checked or downloaded.
    assert not home.models.exists()
    [pid] = home.pids()
    launch = home.record("launch", pid)
    assert "sandbox-exec" not in " ".join(launch["argv"])
    # The key reached the worker only over its pipe.
    assert KEY not in json.dumps(launch)
    assert KEY.encode() not in home.server_logs()
    assert KEY not in (home.logs / "server.log").read_text()
    assert KEY not in home.config_path.read_text()
    events = [record["event"] for record in home.log_file()]
    assert "worker_launched" in events
    launched = next(r for r in home.log_file() if r["event"] == "worker_launched")
    assert launched["mode"] == "external"


def test_vocabulary_is_sent_only_when_allowed_and_its_echo_is_no_speech(home, provider):
    start(home, provider, send_vocabulary=True)
    echo = f"Vocabulary: {', '.join(VOCABULARY)}."
    provider.reply = {"status": 200, "json": {"text": echo}}
    response = home.transcribe(SPEECH)
    assert response.json() == {"text": ""}
    assert provider.requests[0]["fields"]["prompt"].decode() == echo


def test_silent_audio_never_leaves_the_machine(home, provider):
    start(home, provider)
    response = home.transcribe(SILENCE)
    assert response.json() == {"text": ""}
    assert provider.requests == []
    assert home.pids() == []


@pytest.mark.parametrize(
    ("status", "code", "http"),
    [
        (401, "external_unauthorized", 502),
        (429, "external_rejected", 502),
        (503, "external_failed", 502),
    ],
)
def test_provider_failures_are_reported_without_fallback(
    home, provider, status, code, http
):
    start(home, provider)
    provider.reply = {"status": status, "json": {"error": {"message": KEY}}}
    response = home.transcribe(SPEECH)
    assert (response.status_code, response.json()) == (http, {"code": code})
    # One attempt, no retry, no local fallback, nothing downloaded.
    assert len(provider.requests) == 1
    assert not home.models.exists()
    assert KEY.encode() not in home.server_logs()
    # The next dictation starts a fresh worker and can succeed.
    provider.reply = {"status": 200, "json": {"text": "Back."}}
    home.wait_idle()
    assert home.transcribe(SPEECH).json() == {"text": "Back."}


def test_missing_key_refuses_before_any_request(home, provider):
    home.write_external_config(provider="openrouter", model=None)
    home.start_server()
    response = home.transcribe(SPEECH)
    assert (response.status_code, response.json()) == (
        503,
        {"code": "credential_unavailable"},
    )
    assert home.pids() == []
