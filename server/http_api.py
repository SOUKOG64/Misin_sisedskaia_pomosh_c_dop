"""HTTP-обёртка над router.dispatch (нужна только для автономного запуска сервера и тестов; в APK не используется)."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .db import Database
from .router import dispatch
from .services import ApiError, Service

MAX_BODY = 64 * 1024


class Handler(BaseHTTPRequestHandler):
    service = None
    protocol_version = "HTTP/1.0"

    def log_message(self, fmt, *args):  # тише в консоли
        pass

    def _send(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _handle(self, method):
        try:
            parsed = urlparse(self.path)
            query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise ApiError(413, "Слишком большой запрос")
            raw = self.rfile.read(length) if length else b""
            try:
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except ValueError:
                raise ApiError(400, "Некорректный JSON")
            if not isinstance(body, dict):
                raise ApiError(400, "Ожидается JSON-объект")
            token = (self.headers.get("Authorization") or "").replace("Bearer ", "", 1).strip()
            self._send(200, dispatch(self.service, method, parsed.path, query, body, token))
        except ApiError as e:
            self._send(e.status, {"error": e.message})
        except Exception:  # непредвиденная ошибка не должна ронять сервер
            self._send(500, {"error": "Внутренняя ошибка сервера"})

    def do_GET(self): self._handle("GET")
    def do_POST(self): self._handle("POST")
    def do_PUT(self): self._handle("PUT")


def make_server(host="127.0.0.1", port=8000, db_path="neighbors.db", demo=False):
    service = Service(Database(db_path))
    service.ensure_moderator()
    if demo:
        from .seed import seed_demo
        seed_demo(service)
    handler = type("BoundHandler", (Handler,), {"service": service})
    server = ThreadingHTTPServer((host, port), handler)
    server.service = service
    return server
