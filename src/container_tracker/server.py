"""Local web page and JSON API. Listens on 127.0.0.1 only."""

import json
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from typing import Any

from .carriers import CARRIERS
from .store import Store
from .tracker import lookup


class LocalServer(ThreadingHTTPServer):
    server_port: int


def make_server(store: Store, port: int) -> LocalServer:
    options = "".join(f'<option value="{name}">{c.label}</option>' for name, c in CARRIERS.items())
    template = files("container_tracker").joinpath("web/index.html").read_text()
    page = template.replace("<!--carriers-->", options).encode()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass  # keeps shipment numbers out of logs

        def _send(self, status: int, body: bytes, kind: str = "application/json") -> None:
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, value: Any) -> None:
            self._send(status, json.dumps(value).encode())

        def _local(self) -> bool:
            """Refuse other host names, so a website cannot reach this through DNS tricks."""
            bound = server.server_port
            if self.headers.get("Host") in (f"127.0.0.1:{bound}", f"localhost:{bound}"):
                return True
            self._json(403, {"error": "forbidden host"})
            return False

        def do_GET(self) -> None:
            if not self._local():
                return
            if self.path == "/":
                self._send(200, page, "text/html")
            elif self.path == "/api/shipments":
                self._json(200, store.all())
            else:
                self._json(404, {"error": "no such path"})

        def do_POST(self) -> None:
            if not self._local():
                return
            # A JSON content type forces a preflight, so other sites cannot post here.
            if self.path != "/api/track" or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                self._json(404, {"error": "no such path"})
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                if not 0 < length <= 4096:
                    raise ValueError("bad request size")
                body = json.loads(self.rfile.read(length))
                result = lookup(store, str(body["number"]), body.get("carrier") or None)
            except (ValueError, KeyError, TypeError) as error:
                self._json(400, {"error": str(error)})
                return
            self._json(200, asdict(result))

    server = LocalServer(("127.0.0.1", port), Handler)
    return server
