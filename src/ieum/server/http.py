from __future__ import annotations

import mimetypes
import posixpath
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import TYPE_CHECKING, Optional
from urllib.parse import quote, unquote, urlsplit

from ieum.server.routes import RouteIndex

if TYPE_CHECKING:
    from ieum.server.app import SiteServer


_FETCH_MODES = frozenset({"cors", "same-origin", "no-cors"})


def _content_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".html", ".htm"}:
        return "text/html; charset=utf-8"
    if suffix == ".css":
        return "text/css; charset=utf-8"
    if suffix == ".js":
        return "text/javascript; charset=utf-8"
    if suffix == ".json":
        return "application/json; charset=utf-8"
    if suffix == ".svg":
        return "image/svg+xml"
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


class SiteRequestHandler(BaseHTTPRequestHandler):
    server: SiteServer
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        self._handle(head=False)

    def do_HEAD(self) -> None:
        self._handle(head=True)

    def do_POST(self) -> None:
        self._method_not_allowed()

    def do_PUT(self) -> None:
        self._method_not_allowed()

    def do_PATCH(self) -> None:
        self._method_not_allowed()

    def do_DELETE(self) -> None:
        self._method_not_allowed()

    def log_message(self, format: str, *args: object) -> None:
        super().log_message(format, *args)

    def _handle(self, *, head: bool) -> None:
        parsed = urlsplit(self.path)
        normalized = self._normalize_path(parsed.path)
        if normalized is None:
            self._send(
                400,
                "Bad Request\n",
                "text/plain; charset=utf-8",
                head=head,
            )
            return

        try:
            self._serve(
                normalized,
                parsed.query,
                self.headers.get("Sec-Fetch-Mode", "").lower(),
                head=head,
            )
        except (BrokenPipeError, ConnectionResetError):
            return

    @staticmethod
    def _normalize_path(raw_path: str) -> Optional[str]:
        try:
            decoded = unquote(raw_path, errors="strict")
        except UnicodeDecodeError:
            return None
        if (
            not decoded.startswith("/")
            or "\x00" in decoded
            or "\\" in decoded
        ):
            return None
        if any(part == ".." for part in decoded.split("/")):
            return None

        normalized = posixpath.normpath(decoded)
        if not normalized.startswith("/"):
            return None
        normalized = "/" + normalized.lstrip("/")
        if decoded.endswith("/") and normalized != "/":
            normalized += "/"
        return normalized

    def _serve(
        self,
        path: str,
        query: str,
        fetch_mode: str,
        *,
        head: bool,
    ) -> None:
        output_root = self.server.output_root
        routes = self.server.routes

        if path == "/":
            root_index = output_root / "index.html"
            if root_index.is_file():
                self._send_file(root_index, head=head)
                return
            home_url = routes.resolve_home(
                self.headers.get("Accept-Language", "")
            )
            if home_url is not None:
                self._redirect(home_url + _query_suffix(query), 307)
                return
            self._not_found(head=head)
            return

        relative = path.lstrip("/")
        candidate = output_root / relative
        try:
            candidate.resolve(strict=False).relative_to(output_root)
        except ValueError:
            self._send(
                400,
                "Bad Request\n",
                "text/plain; charset=utf-8",
                head=head,
            )
            return

        if candidate.is_dir():
            index = candidate / "index.html"
            if not index.is_file():
                if routes.has_i18n:
                    parsed_route = _parse_i18n_route(path, routes)
                    if parsed_route is not None:
                        requested_language, logical_id = parsed_route
                        fallback = routes.resolve_page(
                            logical_id,
                            requested_language,
                        )
                        if fallback is not None and fallback != path:
                            if fetch_mode in _FETCH_MODES:
                                self._not_found(head=head)
                                return
                            self._redirect(
                                fallback + _query_suffix(query),
                                307,
                            )
                            return
                self._not_found(head=head)
                return
            if not path.endswith("/"):
                location = quote(path, safe="/") + "/" + _query_suffix(query)
                self._redirect(location, 308)
                return
            self._send_file(index, head=head)
            return

        if candidate.is_file():
            self._send_file(candidate, head=head)
            return

        if routes.has_i18n:
            parsed_route = _parse_i18n_route(path, routes)
            if parsed_route is not None:
                requested_language, logical_id = parsed_route
                fallback = routes.resolve_page(
                    logical_id,
                    requested_language,
                )
                if fallback is not None and fallback != path:
                    if fetch_mode in _FETCH_MODES:
                        self._not_found(head=head)
                        return
                    self._redirect(
                        fallback + _query_suffix(query),
                        307,
                    )
                    return

        self._not_found(head=head)

    def _send_file(self, path: Path, *, head: bool) -> None:
        try:
            body = path.read_bytes()
        except OSError:
            self._send(
                500,
                "Internal Server Error\n",
                "text/plain; charset=utf-8",
                head=head,
            )
            return
        self._send(
            200,
            body,
            _content_type(path),
            head=head,
        )

    def _redirect(self, location: str, status: int) -> None:
        self._send(
            status,
            None,
            "text/plain; charset=utf-8",
            head=True,
            extra_headers={"Location": location},
        )

    def _not_found(self, *, head: bool) -> None:
        self._send(
            404,
            "Not Found\n",
            "text/plain; charset=utf-8",
            head=head,
        )

    def _method_not_allowed(self) -> None:
        self._send(
            405,
            "Method Not Allowed\n",
            "text/plain; charset=utf-8",
            extra_headers={"Allow": "GET, HEAD"},
        )

    def _send(
        self,
        status: int,
        body: Optional[bytes | str],
        content_type: str,
        *,
        head: bool = False,
        extra_headers: Optional[dict[str, str]] = None,
    ) -> None:
        if isinstance(body, str):
            payload = body.encode("utf-8")
        elif body is None:
            payload = b""
        else:
            payload = body

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers is not None:
            for name, value in extra_headers.items():
                self.send_header(name, value)
        self.end_headers()
        if not head and status != 304:
            self.wfile.write(payload)


def _parse_i18n_route(
    path: str,
    routes: RouteIndex,
) -> Optional[tuple[str, str]]:
    parts = [part for part in path.strip("/").split("/") if part]
    if not parts or parts[0] not in routes.languages:
        return None

    requested_language = parts[0]
    rest = parts[1:]
    is_index_file = bool(rest and rest[-1] == "index.html")
    if is_index_file:
        rest = rest[:-1]
    elif rest and not path.endswith("/") and "." in rest[-1]:
        return None

    return requested_language, "/".join(rest)


def _query_suffix(query: str) -> str:
    return f"?{query}" if query else ""
