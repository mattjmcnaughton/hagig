"""Test-only OpenAI-compatible speech-to-text server on loopback.

Serves `POST /v1/audio/transcriptions` the way OpenAI and OpenRouter do
(multipart in, `{"text": ...}` out) and records each request it receives:
method, path, headers and the multipart fields, with the uploaded file's
bytes. `reply` sets what it answers: a status and body, or `"hang"` to never
answer. It holds no real key and reaches nothing.
"""

import email.parser
import email.policy
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeProvider:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.reply: dict = {"status": 200, "json": {"text": "Fixture."}}
        self._release = threading.Event()
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                # Keep test output quiet.
                pass

            def do_POST(self) -> None:  # noqa: N802 - http.server naming
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                provider.requests.append(
                    {
                        "path": self.path,
                        "headers": {k.lower(): v for k, v in self.headers.items()},
                        "fields": multipart_fields(
                            self.headers.get("Content-Type", ""), raw
                        ),
                    }
                )
                reply = provider.reply
                if reply.get("hang"):
                    provider._release.wait(60)
                    return
                body = (
                    json.dumps(reply["json"]).encode()
                    if "json" in reply
                    else reply.get("body", b"")
                )
                self.send_response(reply["status"])
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}/v1"

    def close(self) -> None:
        self._release.set()
        self._server.shutdown()
        self._server.server_close()


def multipart_fields(content_type: str, raw: bytes) -> dict[str, bytes]:
    """Each form field's name and payload bytes."""
    message = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(
        f"Content-Type: {content_type}\r\n\r\n".encode() + raw
    )
    fields: dict[str, bytes] = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        payload = part.get_payload(decode=True)
        assert isinstance(name, str) and isinstance(payload, bytes)
        fields[name] = payload
    return fields


def closed_port_url() -> str:
    """A loopback base URL nothing listens on."""
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    return f"http://127.0.0.1:{port}/v1"
