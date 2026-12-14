"""Plain language:
    Serve the public demo over HTTP.

Technical role:
    Validate requests and origins, delegate to the session store and return bounded
    JSON responses.
"""

from __future__ import annotations

import argparse
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
import json
import os
import re
import sys
import threading
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from src.api.demo_history import (
    HistoryRequestError,
    HistoryUnavailableError,
)
from src.api.demo_sessions import (
    DemoCapacityError,
    DemoRequestError,
    DemoSessionManager,
    DemoSessionNotFoundError,
)
from src.geography.world_builder_adapter import WorldBuilderMapError


DEFAULT_HOST = os.getenv("CLASHVERGENCE_DEMO_HOST", "127.0.0.1")
DEFAULT_PORT = int(
    os.getenv("CLASHVERGENCE_DEMO_PORT")
    or os.getenv("PORT")
    or "18766"
)
SESSION_ID_PATTERN = r"[0-9a-f]{32}"
SESSION_PATH = re.compile(rf"\A/demo/sessions/({SESSION_ID_PATTERN})(?:/(state|advance|history))?\Z")


def _allowed_origins_from_env() -> frozenset[str]:
    raw = os.getenv(
        "CLASHVERGENCE_DEMO_ALLOWED_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:5173,http://127.0.0.1:5173",
    )
    return frozenset(item.strip().rstrip("/") for item in raw.split(",") if item.strip())


def _is_loopback_host(host: str) -> bool:
    normalized = host.strip().strip("[]").lower()
    if normalized == "localhost":
        return True
    try:
        return ip_address(normalized).is_loopback
    except ValueError:
        return False


def _allow_insecure_public_bind() -> bool:
    return os.getenv(
        "CLASHVERGENCE_DEMO_ALLOW_INSECURE_NO_PROXY_SECRET", ""
    ).strip().lower() in {"1", "true", "yes", "on"}


class DemoHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        manager: DemoSessionManager,
        *,
        allowed_origins: frozenset[str] | None = None,
        proxy_secret: str | None = None,
        max_concurrent_requests: int = 16,
    ) -> None:
        self.manager = manager
        self.allowed_origins = (
            _allowed_origins_from_env() if allowed_origins is None else allowed_origins
        )
        self.proxy_secret = (
            os.getenv("CLASHVERGENCE_DEMO_PROXY_SECRET", "")
            if proxy_secret is None
            else proxy_secret
        )
        self.request_slots = threading.BoundedSemaphore(max_concurrent_requests)
        super().__init__(server_address, DemoRequestHandler)


class DemoRequestHandler(BaseHTTPRequestHandler):
    server: DemoHTTPServer
    protocol_version = "HTTP/1.1"

    def _request_origin(self) -> str | None:
        origin = self.headers.get("Origin")
        return origin.rstrip("/") if origin else None

    def _origin_allowed(self) -> bool:
        origin = self._request_origin()
        return origin is None or origin in self.server.allowed_origins

    def _proxy_authorized(self) -> bool:
        expected = self.server.proxy_secret
        if not expected:
            return True
        supplied = self.headers.get("X-Clashvergence-Proxy-Secret", "")
        return hmac.compare_digest(supplied, expected)

    def _send_json(
        self,
        status: int | HTTPStatus,
        payload: dict[str, Any],
        *,
        request_id: str,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=True, sort_keys=True).encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Request-ID", request_id)
        origin = self._request_origin()
        if origin is not None and origin in self.server.allowed_origins:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise DemoRequestError("Content-Type must be application/json.")
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            self.close_connection = True
            raise DemoRequestError("Content-Length is required.")
        try:
            content_length = int(raw_length)
        except ValueError as error:
            self.close_connection = True
            raise DemoRequestError("Content-Length must be an integer.") from error
        body_limit = self.server.manager.limits.max_payload_bytes + 64 * 1024
        if content_length < 0 or content_length > body_limit:
            self.close_connection = True
            raise DemoRequestError(
                f"Request body exceeds the {body_limit}-byte demo limit."
            )
        raw_body = self.rfile.read(content_length)
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise DemoRequestError("Request body must be valid UTF-8 JSON.") from error
        if not isinstance(payload, dict):
            raise DemoRequestError("Request body must be a JSON object.")
        return payload

    @staticmethod
    def _reject_unknown_fields(payload: dict[str, Any], allowed: set[str]) -> None:
        unknown = sorted(set(payload) - allowed)
        if unknown:
            raise DemoRequestError(
                "Unsupported request field(s): " + ", ".join(unknown)
            )

    def _dispatch(self, method: str) -> tuple[int | HTTPStatus, dict[str, Any]]:
        path = urlsplit(self.path).path.rstrip("/") or "/"
        if method == "POST" and path == "/demo/sessions":
            payload = self._read_json()
            self._reject_unknown_fields(
                payload,
                {"map", "num_factions", "seed", "target_turns"},
            )
            session, state = self.server.manager.create(
                map_data=payload.get("map"),
                num_factions=payload.get("num_factions", 4),
                seed=payload.get("seed"),
                target_turns=payload.get("target_turns", 25),
            )
            return HTTPStatus.CREATED, {
                "session_id": session.session_id,
                "state": state,
                "limits": self.server.manager.limits.public_dict(),
            }

        match = SESSION_PATH.fullmatch(path)
        if match is None:
            return HTTPStatus.NOT_FOUND, {"error": "Unknown demo endpoint."}
        session_id, action = match.groups()

        if method == "GET" and action in (None, "state"):
            return HTTPStatus.OK, {"state": self.server.manager.state(session_id)}
        if method == "DELETE" and action is None:
            deleted = self.server.manager.delete(session_id)
            if not deleted:
                raise DemoSessionNotFoundError(
                    "Demo session was not found or has expired."
                )
            return HTTPStatus.OK, {"ok": True}
        if method == "POST" and action == "advance":
            payload = self._read_json()
            self._reject_unknown_fields(payload, set())
            state, event_count = self.server.manager.advance(session_id)
            return HTTPStatus.OK, {
                "state": state,
                "turn": state["turn"],
                "event_count": event_count,
            }
        if method == "POST" and action == "history":
            payload = self._read_json()
            self._reject_unknown_fields(payload, {"faction_name", "length"})
            result = self.server.manager.generate_history(
                session_id,
                faction_name=payload.get("faction_name"),
                length=payload.get("length", "abridged"),
            )
            return HTTPStatus.OK, result
        return HTTPStatus.METHOD_NOT_ALLOWED, {"error": "Method not allowed."}

    def _handle(self, method: str) -> None:
        request_id = uuid4().hex
        path = urlsplit(self.path).path.rstrip("/") or "/"
        if method == "GET" and path == "/healthz":
            self._send_json(
                HTTPStatus.OK,
                {"ok": True},
                request_id=request_id,
            )
            return
        if not self._proxy_authorized():
            self.close_connection = True
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"error": "This demo endpoint requires the website proxy."},
                request_id=request_id,
            )
            return
        if not self._origin_allowed():
            # A rejected mutating request may still have an unread body. Closing
            # prevents those bytes from being parsed as the next HTTP request.
            self.close_connection = True
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"error": "This origin is not allowed to use the demo service."},
                request_id=request_id,
            )
            return
        if not self.server.request_slots.acquire(blocking=False):
            self.close_connection = True
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {"error": "The demo service is busy. Please try again shortly."},
                request_id=request_id,
            )
            return
        try:
            try:
                status, payload = self._dispatch(method)
            except DemoSessionNotFoundError as error:
                status, payload = HTTPStatus.NOT_FOUND, {"error": str(error)}
            except (DemoRequestError, WorldBuilderMapError, HistoryRequestError) as error:
                status, payload = HTTPStatus.BAD_REQUEST, {"error": str(error)}
            except DemoCapacityError as error:
                status, payload = HTTPStatus.TOO_MANY_REQUESTS, {"error": str(error)}
            except HistoryUnavailableError:
                status, payload = HTTPStatus.SERVICE_UNAVAILABLE, {
                    "error": "AI history generation is temporarily unavailable. The simulation can still continue."
                }
            except Exception as error:  # pragma: no cover - last-resort HTTP boundary
                print(
                    f"demo request {request_id} failed: {type(error).__name__}: {error}",
                    file=sys.stderr,
                )
                status, payload = HTTPStatus.INTERNAL_SERVER_ERROR, {
                    "error": "The demo service could not complete this request."
                }
        finally:
            self.server.request_slots.release()
        self._send_json(status, payload, request_id=request_id)

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._handle("GET")

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._handle("POST")

    def do_DELETE(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._handle("DELETE")

    def do_OPTIONS(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        request_id = uuid4().hex
        if not self._origin_allowed():
            self._send_json(
                HTTPStatus.FORBIDDEN,
                {"error": "This origin is not allowed to use the demo service."},
                request_id=request_id,
            )
            return
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Request-ID", request_id)
        origin = self._request_origin()
        if origin is not None:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "600")
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        print(f"{self.address_string()} - {format % args}", file=sys.stderr)


def create_demo_http_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    *,
    manager: DemoSessionManager | None = None,
    allowed_origins: frozenset[str] | None = None,
    proxy_secret: str | None = None,
) -> DemoHTTPServer:
    effective_proxy_secret = (
        os.getenv("CLASHVERGENCE_DEMO_PROXY_SECRET", "")
        if proxy_secret is None
        else proxy_secret
    ).strip()
    if (
        not effective_proxy_secret
        and not _is_loopback_host(host)
        and not _allow_insecure_public_bind()
    ):
        raise RuntimeError(
            "CLASHVERGENCE_DEMO_PROXY_SECRET is required when the demo service "
            "binds to a non-loopback host. Set an explicit secret, bind to "
            "127.0.0.1, or opt out only for isolated local development."
        )
    return DemoHTTPServer(
        (host, port),
        manager or DemoSessionManager(),
        allowed_origins=allowed_origins,
        proxy_secret=effective_proxy_secret,
    )


def serve_demo(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    server = create_demo_http_server(host, port)
    print(f"Clashvergence demo API listening on http://{host}:{server.server_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Serve ephemeral Clashvergence demo sessions.")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", default=DEFAULT_PORT, type=int)
    return parser.parse_args()


def main() -> None:
    arguments = _parse_args()
    serve_demo(arguments.host, arguments.port)


if __name__ == "__main__":
    main()


__all__ = [
    "DemoHTTPServer",
    "DemoRequestHandler",
    "create_demo_http_server",
    "serve_demo",
]
