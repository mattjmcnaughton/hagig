"""The server process (TDD section 5; backend/PROTOCOL.md).

Started on demand by a client as `python -I -m hagig.server`. It takes the
lifetime lock; a loser exits 0 so its client attaches to the winner. Only the
lock holder removes a stale socket, and it binds the private socket itself,
0600 from creation, for uvicorn to serve. There is no TCP listener. After
`POST /v1/stop`, SIGTERM or SIGINT it answers active work, reaps the worker,
removes its socket and exits.
"""

import asyncio
import contextlib
import logging
import os
import signal
import socket
import stat
from collections.abc import Awaitable, Callable, Generator, Mapping
from pathlib import Path

import structlog
import uvicorn

from hagig.app import create_app
from hagig.config import Config, ConfigError, load_config
from hagig.credentials import Keychain
from hagig.launcher import Launcher, worker_env
from hagig.logging import LogFile, configure_logging
from hagig.manifest import Manifest, ManifestError, load_manifest
from hagig.paths import (
    PathError,
    ServerLock,
    config_file,
    ensure_logs_dir,
    ensure_runtime_dir,
    models_dir,
    socket_path,
)
from hagig.services.requests import Deadlines, RequestService
from hagig.services.supervisor import RemoteSettings, Supervisor, WorkerSettings

log = structlog.get_logger()

EXIT_FAILURE = 1
EXIT_CONFIG = 2
SERVER_LOG = "server.log"
# uvicorn's bound for connections still open at exit; stop drains first.
_SHUTDOWN_SECONDS = 3


class _Server(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self) -> Generator[None, None, None]:
        # `_serve` turns SIGTERM and SIGINT into a stop. uvicorn's handler
        # would re-raise the signal on exit, before the worker is reaped.
        yield


def run(
    env: Mapping[str, str],
    *,
    launcher: Launcher | None = None,
    deadlines: Deadlines | None = None,
    grace_seconds: float = 1.0,
    before_exit: Callable[[], Awaitable[None]] | None = None,
    manifests: Callable[[str], Manifest] = load_manifest,
    read_key: Callable[[str], str | None] | None = None,
    engines: frozenset[str] | None = None,
) -> int:
    """Serve until stopped. Returns the process exit status.

    `manifests` maps the configured alias to its tracked manifest; tests
    inject synthetic manifests so installations stay small.

    `before_exit` runs after a stop has drained, before the socket is removed;
    tests use it to hold the stopping state.

    `read_key` returns the external provider's API key (default: the macOS
    Keychain); it is called only in external mode, at each worker launch.
    `engines` overrides the engines this build carries (`hagig.build`).
    """
    log_file, log_code = _open_log_file(env)
    configure_logging(log_file)
    _silence_stdlib_loggers()
    if log_code is not None:
        # Only stderr hears this; the server runs on without a log file.
        log.warning("log_file_unavailable", code=log_code)
    code = None
    try:
        config = load_config(config_file(env))
        manifest = (
            manifests(config.model.id)
            if config.model is not None and not config.external
            else None
        )
        runtime = ensure_runtime_dir(env)
        path = socket_path(runtime)
        models = models_dir(env)
        lock = ServerLock.acquire(runtime)
    except (ConfigError, ManifestError, PathError) as error:
        code = error.code
    if code is not None:
        log.error("server_start_failed", code=code)
        return EXIT_CONFIG if code.startswith("config") else EXIT_FAILURE
    if lock is None:
        log.info("server_already_running")
        return 0
    inode = None
    try:
        sock, inode = _bind(path)
        settings = WorkerSettings(
            launcher=launcher or Launcher(),
            mode=config.inference.network_isolation,
            env=worker_env(env),
            models_root=models,
            manifest=manifest,
            vocabulary=config.sent_vocabulary,
            grace_seconds=grace_seconds,
            remote=_remote(config, read_key or Keychain().read),
            **({"engines": engines} if engines is not None else {}),
        )
        asyncio.run(
            _serve(
                config,
                settings,
                deadlines or Deadlines(),
                sock,
                before_exit,
                lambda: _unlink_ours(path, inode),
            )
        )
        # Before the lock goes: `hagig stop` returns once it is free.
        log.info("server_stopped")
    except PathError as error:
        log.error("server_start_failed", code=error.code)
        return EXIT_FAILURE
    finally:
        if inode is not None:
            _unlink_ours(path, inode)
        lock.release()
    return 0


async def _serve(
    config: Config,
    settings: WorkerSettings,
    deadlines: Deadlines,
    sock: socket.socket,
    before_exit: Callable[[], Awaitable[None]] | None,
    remove_socket: Callable[[], None],
) -> None:
    supervisor = Supervisor(settings)
    service = RequestService(config, supervisor, deadlines)
    server = _Server(
        uvicorn.Config(
            create_app(service),
            ws="none",
            lifespan="off",
            access_log=False,
            log_config=None,
            server_header=False,
            use_colors=False,
            timeout_graceful_shutdown=_SHUTDOWN_SECONDS,
        )
    )
    log.info("server_started", mode="external" if config.external else settings.mode)
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, service.stop)
    serving = asyncio.create_task(server.serve(sockets=[sock]))
    stopped = asyncio.create_task(service.stop_requested.wait())
    try:
        await asyncio.wait({serving, stopped}, return_when=asyncio.FIRST_COMPLETED)
        if stopped.done() and not serving.done():
            await service.drain()
            if before_exit is not None:
                await before_exit()
            # New clients now see a refused connection; then the listener closes.
            remove_socket()
            server.should_exit = True
        await serving
    finally:
        stopped.cancel()
        await supervisor.shutdown()


def _remote(
    config: Config, read_key: Callable[[str], str | None]
) -> RemoteSettings | None:
    if not config.external:
        return None
    transcription = config.transcription
    return RemoteSettings(
        provider=transcription.provider,
        base_url=transcription.endpoint,
        model=transcription.model_name,
        read_key=read_key,
    )


def _open_log_file(env: Mapping[str, str]) -> tuple[LogFile | None, str | None]:
    """`<logs>/server.log`, or None and a stable code. Never fails startup."""
    code = None
    try:
        logs = ensure_logs_dir(env)
    except PathError as error:
        code = error.code
    if code is not None:
        return None, code
    log_file = LogFile.open(logs / SERVER_LOG)
    return log_file, None if log_file is not None else "log_file_refused"


def _bind(path: Path) -> tuple[socket.socket, int]:
    """Bind the private socket, removing a stale one first. We hold the lock."""
    uid = os.getuid()
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        info = None
    if info is not None:
        # Only an owner-validated socket is stale; anything else fails closed.
        if not stat.S_ISSOCK(info.st_mode) or info.st_uid != uid:
            raise PathError("socket_unsafe")
        os.unlink(path)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    bound = False
    previous = os.umask(0o177)
    try:
        sock.bind(os.fsencode(path))
        bound = True
    except OSError:
        pass
    finally:
        os.umask(previous)
    if not bound:
        sock.close()
        raise PathError("socket_unavailable")
    info = os.lstat(path)
    if stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != uid:
        sock.close()
        raise PathError("socket_unsafe")
    sock.listen(64)
    return sock, info.st_ino


def _unlink_ours(path: Path, inode: int) -> None:
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return
    if stat.S_ISSOCK(info.st_mode) and info.st_ino == inode:
        os.unlink(path)


def _silence_stdlib_loggers() -> None:
    # uvicorn's and asyncio's loggers bypass the structlog allowlist, and
    # Python's last-resort handler would print their warnings and tracebacks.
    # uvicorn.access is cut off from "uvicorn" (propagate=False) by
    # access_log=False, so it needs its own handler to avoid lastResort.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "asyncio", "fastapi"):
        logger = logging.getLogger(name)
        logger.handlers = [logging.NullHandler()]
        logger.propagate = False


def main() -> None:
    raise SystemExit(run(os.environ))


if __name__ == "__main__":
    main()
