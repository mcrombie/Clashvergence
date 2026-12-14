"""Plain language:
    Connect a local browser or observer to a run directory.

Technical role:
    Expose state and turn handlers over HTTP and serve the assembled local client.
"""

from __future__ import annotations

from dataclasses import replace
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
from typing import Any
from urllib.parse import urlsplit

from src.gameplay.interactive_driver import (
    InteractiveActionError,
    InteractiveSessionError,
    build_interactive_state_payload,
    submit_player_action,
)
from src.api.world_builder_view import build_world_builder_snapshot
from src.gameplay.observer_view import build_observer_snapshot
from src.gameplay.session import advance_one_turn
from src.gameplay.session_types import RunSession
from src.persistence.world_serialization import deserialize_world, serialize_world
from src.visualization.assets import render_page


MAX_JSON_BODY_BYTES = 256 * 1024 * 1024


def build_game_state_payload(
    session: RunSession,
    *,
    turn_result: Any | None = None,
) -> dict[str, Any]:
    """Build the JSON payload consumed by the local game UI."""
    return build_interactive_state_payload(session, turn_result=turn_result)


class GameServer(ThreadingHTTPServer):
    """Small stateful HTTP server for one local game session."""

    def __init__(self, server_address, session: RunSession):
        super().__init__(server_address, GameRequestHandler)
        self.session = session
        self.session_lock = threading.Lock()


def create_game_server(
    session: RunSession,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> GameServer:
    return GameServer((host, port), session)


def serve_game_session(
    session: RunSession,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> None:
    server = create_game_server(session, host=host, port=port)
    actual_host, actual_port = server.server_address
    print(f"Game server running at http://{actual_host}:{actual_port}/")
    print(f"Snapshots will be written to {session.run_dir}")
    print("Press Ctrl+C to stop the server.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping game server.")
    finally:
        server.server_close()


class GameRequestHandler(BaseHTTPRequestHandler):
    server: GameServer

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path in {"/", "/index.html"}:
            self._send_html(GAME_CLIENT_HTML)
            return
        if path == "/api/health":
            self._send_json({"ok": True, "turn": self.server.session.world.turn})
            return
        if path == "/api/state":
            with self.server.session_lock:
                payload = build_game_state_payload(self.server.session)
            self._send_json(payload)
            return
        if path == "/api/world":
            with self.server.session_lock:
                payload = build_world_builder_snapshot(
                    self.server.session.world,
                    self.server.session.config.player_faction,
                )
                payload["ok"] = True
            self._send_json(payload)
            return
        if path == "/api/save":
            with self.server.session_lock:
                payload = serialize_world(self.server.session.world)
            self._send_json(payload)
            return
        self._send_error_json(HTTPStatus.NOT_FOUND, "Unknown endpoint.")

    def do_POST(self) -> None:
        path = urlsplit(self.path).path

        try:
            body = self._read_json_body()
        except ValueError as error:
            self._send_error_json(HTTPStatus.BAD_REQUEST, str(error))
            return

        if path == "/api/load":
            try:
                new_world = deserialize_world(body)
            except (ValueError, KeyError, TypeError) as error:
                self._send_error_json(HTTPStatus.BAD_REQUEST, str(error))
                return
            with self.server.session_lock:
                self.server.session.world = new_world
                self.server.session.config = replace(
                    self.server.session.config,
                    mode="observer-server",
                    player_faction=None,
                )
                payload = build_observer_snapshot(self.server.session.world)
                payload["ok"] = True
            self._send_json(payload)
            return

        if path == "/api/perspective":
            requested_faction = body.get("faction")
            if requested_faction is not None:
                requested_faction = str(requested_faction).strip() or None

            with self.server.session_lock:
                session = self.server.session
                if requested_faction is not None and requested_faction not in session.world.factions:
                    self._send_error_json(
                        HTTPStatus.BAD_REQUEST,
                        f"Unknown faction: {requested_faction}",
                    )
                    return
                session.config = replace(
                    session.config,
                    mode="game-server" if requested_faction else "observer-server",
                    player_faction=requested_faction,
                )
                payload = build_game_state_payload(session)
            self._send_json(payload)
            return

        if path == "/api/advance":
            with self.server.session_lock:
                turn_result = advance_one_turn(self.server.session, verbose=False)
                payload = build_game_state_payload(self.server.session, turn_result=turn_result)
            self._send_json(payload)
            return

        if path != "/api/action":
            self._send_error_json(HTTPStatus.NOT_FOUND, "Unknown endpoint.")
            return

        action_id = str(body.get("action_id") or "").strip()

        with self.server.session_lock:
            session = self.server.session
            try:
                turn_result = submit_player_action(
                    session,
                    action_id,
                    verbose=False,
                )
            except InteractiveActionError as error:
                payload = build_game_state_payload(session)
                payload["ok"] = False
                payload["error"] = str(error)
                payload["legal_action_ids"] = error.legal_action_ids
                self._send_json(payload, status=HTTPStatus.BAD_REQUEST)
                return
            except InteractiveSessionError as error:
                self._send_error_json(HTTPStatus.BAD_REQUEST, str(error))
                return
            payload = build_game_state_payload(session, turn_result=turn_result)
        self._send_json(payload)

    def log_message(self, format, *args) -> None:
        return

    def _read_json_body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ValueError("Invalid Content-Length.") from error

        if length <= 0:
            return {}
        if length > MAX_JSON_BODY_BYTES:
            raise ValueError("Request body is too large.")

        raw_body = self.rfile.read(length)
        try:
            parsed = json.loads(raw_body.decode("utf-8"))
        except json.JSONDecodeError as error:
            raise ValueError("Request body must be valid JSON.") from error
        if not isinstance(parsed, dict):
            raise ValueError("Request body must be a JSON object.")
        return parsed

    def _send_html(self, content: str, status: HTTPStatus = HTTPStatus.OK) -> None:
        payload = content.encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_json(
        self,
        payload: dict[str, Any],
        *,
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        raw_payload = json.dumps(payload, ensure_ascii=True, sort_keys=True).encode("utf-8")
        self.send_response(int(status))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw_payload)))
        self.end_headers()
        self.wfile.write(raw_payload)

    def _send_error_json(self, status: HTTPStatus, message: str) -> None:
        self._send_json(
            {
                "ok": False,
                "error": message,
            },
            status=status,
        )


GAME_CLIENT_HTML = render_page("game_client")
