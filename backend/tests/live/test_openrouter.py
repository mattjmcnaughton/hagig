"""Live external transcription against OpenRouter (opt-in; never in CI).

Set `HAGIG_LIVE_OPENROUTER_KEY` to a low-limit key to run; otherwise every
test skips. It runs the real CLI, server and remote worker against
`openrouter.ai` and costs a fraction of a cent. Linux only: the egress check
reads `/proc`. Evidence of one run, not a guarantee (constitution section 6).
"""

import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from tests.support.harness import Home, short_runtime_base, wait_for

KEY = os.environ.get("HAGIG_LIVE_OPENROUTER_KEY", "")
pytestmark = [
    pytest.mark.skipif(not KEY, reason="HAGIG_LIVE_OPENROUTER_KEY not set"),
    pytest.mark.skipif(sys.platform != "linux", reason="reads /proc"),
]
SPEECH = Path(__file__).parents[1] / "fixtures" / "speech.wav"
SERVE_LIVE = Path(__file__).parents[1] / "support" / "serve_live.py"
HAGIG = str(Path(sys.executable).parent / "hagig")


@pytest.fixture
def home(tmp_path):
    with short_runtime_base() as runtime_base:
        user = Home(tmp_path, runtime_base)
        try:
            yield user
        finally:
            user.cleanup()
            for process in user.servers:
                if process.poll() is None:
                    process.kill()


def start(home, key=KEY, **config):
    home.write_external_config(**config)
    process = subprocess.Popen(
        [sys.executable, "-I", str(SERVE_LIVE)],
        env=home.env,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=open(home.root / "server-0.log", "wb"),  # noqa: SIM115
        start_new_session=True,
    )
    assert process.stdin is not None
    process.stdin.write(f"{key}\n".encode())
    process.stdin.close()
    home.servers.append(process)
    wait_for(home.ready, timeout=15)
    return process


def transcribe(home):
    return subprocess.run(
        [HAGIG, "transcribe", str(SPEECH)],
        env=home.env,
        capture_output=True,
        timeout=150,
    )


def descendants(pid):
    """Every process below `pid`."""
    found, frontier = [], [pid]
    while frontier:
        parent = frontier.pop()
        for task in Path(f"/proc/{parent}/task").glob("*"):
            children = (task / "children").read_text().split()
            found += [int(c) for c in children]
            frontier += [int(c) for c in children]
    return found


def tcp_inodes():
    inodes = set()
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        for line in Path(table).read_text().splitlines()[1:]:
            inodes.add(line.split()[9])
    return inodes


_HAGIG_PROCESSES = (b"bin/hagig ", b"serve_live.py", b"-m hagig.")


class EgressWatch:
    """Samples which Hagig processes (the CLI, server and worker) hold a TCP
    socket, every 5 ms, while a request runs."""

    def __init__(self):
        self.with_tcp: set[str] = set()
        self.seen: set[str] = set()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        own = os.getpid()
        while not self._stop.is_set():
            inodes = tcp_inodes()
            for proc in Path("/proc").glob("[0-9]*"):
                if int(proc.name) == own:
                    continue
                try:
                    argv = proc.joinpath("cmdline").read_bytes().replace(b"\0", b" ")
                    if not any(m in argv for m in _HAGIG_PROCESSES):
                        continue
                    links = [os.readlink(fd) for fd in proc.joinpath("fd").iterdir()]
                except OSError:
                    continue
                command = argv.decode().strip()
                self.seen.add(command)
                sockets = {link[8:-1] for link in links if link.startswith("socket:[")}
                if sockets & inodes:
                    self.with_tcp.add(command)
            time.sleep(0.005)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_):
        self._stop.set()
        self._thread.join()


def process_texts(home, server):
    """Every argv and environment in the server's process tree."""
    texts = []
    for pid in [server.pid, *descendants(server.pid)]:
        for name in ("cmdline", "environ"):
            with contextlib.suppress(OSError):
                texts.append(Path(f"/proc/{pid}/{name}").read_bytes())
    return b"\n".join(texts)


def test_openrouter_transcribes_with_egress_only_from_the_remote_worker(home):
    server = start(home, provider="openrouter", model=None)
    status = home.status()
    assert status["transcription"] == {"mode": "external", "provider": "openrouter"}
    assert status["settings"]["model_id"] == "openai/whisper-large-v3-turbo"
    with EgressWatch() as watch:
        result = transcribe(home)
        leaked = process_texts(home, server)
    print("transcript:", result.stdout.decode().strip())
    print("hagig processes seen:", sorted(watch.seen))
    print("hagig processes with a TCP socket:", sorted(watch.with_tcp))
    assert result.returncode == 0, result.stderr
    assert "project" in result.stdout.decode().lower()
    # The CLI, server and worker all ran; only the worker held a TCP socket.
    assert any("serve_live.py" in c for c in watch.seen)
    assert any("bin/hagig transcribe" in c for c in watch.seen)
    assert any(c.endswith("-m hagig.worker") for c in watch.seen)
    assert watch.with_tcp
    assert all(c.endswith("-I -m hagig.worker") for c in watch.with_tcp)
    # No model, no download, and the key nowhere but the Keychain stand-in.
    assert not home.models.exists()
    assert KEY.encode() not in leaked
    assert KEY.encode() not in home.server_logs()
    assert KEY not in (home.logs / "server.log").read_text()
    assert KEY not in home.config_path.read_text()
    events = [json.loads(line)["event"] for line in (home.logs / "server.log").open()]
    assert "request_completed" in events


def test_vocabulary_prompt_is_accepted_by_openrouter(home):
    start(home, provider="openrouter", model=None, send_vocabulary=True)
    result = transcribe(home)
    assert result.returncode == 0, result.stderr
    assert "project" in result.stdout.decode().lower()


def test_wrong_key_is_unauthorized_with_no_fallback(home):
    start(home, key="sk-or-v1-0000000000000000wrong", provider="openrouter", model=None)
    result = transcribe(home)
    assert (result.returncode, result.stdout, result.stderr) == (
        1,
        b"",
        b"external_unauthorized\n",
    )
    assert not home.models.exists()


def test_unreachable_provider_is_reported_without_fallback(home):
    start(home, provider="custom", base_url="https://127.0.0.1:9/v1", model="m")
    result = transcribe(home)
    assert (result.returncode, result.stderr) == (1, b"external_unreachable\n")
    assert not home.models.exists()
