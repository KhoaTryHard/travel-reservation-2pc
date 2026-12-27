"""HTTP cục bộ, session và các tài nguyên tĩnh của dashboard."""

import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from travel2pc.shared.contracts import ApiError
from travel2pc.shared.rpc import LoopbackHTTPServer

from .api import DashboardAPI

STATIC_TYPES = {
    '.html': 'text/html; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
}


def read_static(root: Path, url_path: str) -> tuple[bytes, str] | None:
    """Return (body, content type) for a whitelisted file under root, else None.

    Only .html/.css/.js, no dot-files, no parent segments, no symlink escape."""
    rel = unquote(url_path)
    if rel == '/':
        rel = '/index.html'
    if not rel.startswith('/') or '\x00' in rel or '\\' in rel:
        return None
    parts = rel.split('/')[1:]
    if any(part in ('', '.', '..') or part.startswith('.') for part in parts):
        return None
    target = root.joinpath(*parts)
    kind = STATIC_TYPES.get(target.suffix.lower())
    if kind is None:
        return None
    try:
        resolved = target.resolve(strict=True)
        if root not in resolved.parents or not resolved.is_file():
            return None
        return resolved.read_bytes(), kind
    except OSError:
        return None


def create_http_server(
    api: DashboardAPI, port: int = 8080, static_dir: str | Path | None = None, *, data_id: str = ''
) -> ThreadingHTTPServer:
    session_token = secrets.token_urlsafe(32)
    static_root = Path(static_dir).resolve() if static_dir is not None else None

    class Handler(BaseHTTPRequestHandler):
        def _respond(self, status: int, result: dict) -> None:
            body = json.dumps(result, ensure_ascii=False, allow_nan=False).encode('utf-8')
            try:
                self.send_response(status)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def _respond_static(self, body: bytes, content_type: str) -> None:
            try:
                self.send_response(200)
                self.send_header('Content-Type', content_type)
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header(
                    'Content-Security-Policy',
                    "default-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
                )
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def _handle(self, method: str) -> None:
            try:
                self.connection.settimeout(5)
                hosts = {
                    f'127.0.0.1:{self.server.server_port}',
                    f'localhost:{self.server.server_port}',
                }
                host = self.headers.get('Host', '')
                if len(self.headers.get_all('Host', [])) != 1 or host not in hosts:
                    raise ApiError(403, 'invalid_host', 'Invalid Host')
                origin = self.headers.get('Origin')
                if (
                    len(self.headers.get_all('Origin', [])) > 1
                    or origin is not None
                    and origin != 'http://' + host
                ):
                    raise ApiError(403, 'invalid_origin', 'Cross-origin request rejected')
                path = urlsplit(self.path).path
                if method == 'GET' and path == '/api/session':
                    self._respond(200, {'session_token': session_token, 'data_id': data_id})
                    return
                if method == 'GET' and static_root is not None and not path.startswith('/api/'):
                    found = read_static(static_root, path)
                    if found is None:
                        raise ApiError(404, 'not_found', 'Unknown path')
                    self._respond_static(*found)
                    return
                data = {}
                if method == 'POST':
                    supplied = self.headers.get('X-Session-Token', '')
                    if len(
                        self.headers.get_all('X-Session-Token', [])
                    ) != 1 or not secrets.compare_digest(
                        supplied.encode('utf-8'), session_token.encode('ascii')
                    ):
                        raise ApiError(403, 'invalid_session', 'Session token required')
                    if self.headers.get('Transfer-Encoding'):
                        raise ApiError(400, 'invalid_input', 'Transfer encoding unsupported')
                    lengths = self.headers.get_all('Content-Length', [])
                    if len(lengths) != 1:
                        raise ApiError(400, 'invalid_input', 'Exactly one Content-Length required')
                    try:
                        size = int(lengths[0])
                    except ValueError as exc:
                        raise ApiError(400, 'invalid_input', 'Invalid Content-Length') from exc
                    if not 0 <= size <= 65536:
                        raise ApiError(413, 'request_too_large', 'Request limit is 64 KiB')
                    if self.headers.get_content_type() != 'application/json':
                        raise ApiError(400, 'invalid_input', 'application/json required')
                    try:
                        data = json.loads(self.rfile.read(size))
                    except (ValueError, UnicodeError) as exc:
                        raise ApiError(400, 'invalid_input', 'Invalid JSON') from exc
                    if not isinstance(data, dict):
                        raise ApiError(400, 'invalid_input', 'JSON object required')
                status, result = api.dispatch(method, path, data)
                if path == '/api/overview':
                    result = {**result, 'data_id': data_id}
                self._respond(status, result)
            except ApiError as exc:
                self._respond(exc.status, exc.body())
            except (TimeoutError, OSError):
                self._respond(400, ApiError(400, 'invalid_input', 'Incomplete request').body())

        def do_GET(self) -> None:
            self._handle('GET')

        def do_POST(self) -> None:
            self._handle('POST')

        def log_message(self, *args: Any) -> None:
            pass

    return LoopbackHTTPServer(('127.0.0.1', port), Handler)
