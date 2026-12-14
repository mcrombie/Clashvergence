"""Plain language:
    Protect the behavior of the public demo protocol.

Technical role:
    Exercise HTTP responses, request validation and session handling through regression
    cases.
"""

import http.client
import json
import threading
import unittest
from unittest.mock import patch

from src.api.demo_server import create_demo_http_server
from src.api.demo_sessions import DemoSessionManager
from tests.test_demo_sessions import _demo_map


class DemoServerTests(unittest.TestCase):
    def setUp(self):
        self.manager = DemoSessionManager(
            history_generator=lambda source, *, length: (
                f"Recorded history of {source['focal_faction']['display_name']}",
                "test-model",
            )
        )
        self.server = create_demo_http_server(
            "127.0.0.1",
            0,
            manager=self.manager,
            allowed_origins=frozenset({"https://site.example"}),
            proxy_secret="test-proxy-secret",
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_port, timeout=20
        )

    def tearDown(self):
        self.connection.close()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def request(self, method, path, payload=None, *, origin=None, proxy_secret="test-proxy-secret"):
        headers = {}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if origin is not None:
            headers["Origin"] = origin
        if proxy_secret is not None:
            headers["X-Clashvergence-Proxy-Secret"] = proxy_secret
        self.connection.request(method, path, body=body, headers=headers)
        response = self.connection.getresponse()
        parsed = json.loads(response.read().decode("utf-8") or "{}")
        return response.status, response.getheaders(), parsed

    def test_create_advance_history_state_and_delete_contract(self):
        status, headers, created = self.request(
            "POST",
            "/demo/sessions",
            {
                "map": _demo_map(),
                "num_factions": 2,
                "seed": "http-test",
                "target_turns": 2,
            },
            origin="https://site.example",
        )
        self.assertEqual(status, 201)
        self.assertTrue(dict(headers).get("X-Request-ID"))
        self.assertEqual(dict(headers).get("Access-Control-Allow-Origin"), "https://site.example")
        session_id = created["session_id"]
        focal_name = created["state"]["factions"][0]["name"]

        status, _headers, advanced = self.request(
            "POST", f"/demo/sessions/{session_id}/advance", {}
        )
        self.assertEqual(status, 200)
        self.assertEqual(advanced["turn"], 1)
        self.assertEqual(advanced["state"]["turn"], 1)

        status, _headers, state = self.request("GET", f"/demo/sessions/{session_id}")
        self.assertEqual(status, 200)
        self.assertEqual(state["state"]["turn"], 1)

        status, _headers, history = self.request(
            "POST",
            f"/demo/sessions/{session_id}/history",
            {"faction_name": focal_name, "length": "abridged"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(history["model"], "test-model")
        self.assertFalse(history["cached"])

        status, _headers, deleted = self.request(
            "DELETE", f"/demo/sessions/{session_id}"
        )
        self.assertEqual(status, 200)
        self.assertTrue(deleted["ok"])
        status, _headers, missing = self.request("GET", f"/demo/sessions/{session_id}")
        self.assertEqual(status, 404)
        self.assertIn("expired", missing["error"])

    def test_health_is_public_but_demo_endpoints_require_proxy_secret(self):
        status, _headers, payload = self.request(
            "GET", "/healthz", proxy_secret=None
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"ok": True})

        status, _headers, payload = self.request(
            "POST", "/demo/sessions", {"map": _demo_map()}, proxy_secret=None
        )
        self.assertEqual(status, 403)
        self.assertIn("proxy", payload["error"])

    def test_public_bind_requires_proxy_secret(self):
        with patch.dict(
            "os.environ",
            {"CLASHVERGENCE_DEMO_ALLOW_INSECURE_NO_PROXY_SECRET": ""},
        ):
            with self.assertRaisesRegex(RuntimeError, "PROXY_SECRET is required"):
                create_demo_http_server(
                    "0.0.0.0",
                    0,
                    manager=self.manager,
                    proxy_secret="",
                )

    def test_rejects_unknown_origin_and_unknown_endpoint(self):

        status, _headers, payload = self.request(
            "POST",
            "/demo/sessions",
            {"map": _demo_map()},
            origin="https://attacker.example",
        )
        self.assertEqual(status, 403)
        self.assertIn("origin", payload["error"])

        status, _headers, payload = self.request("GET", "/demo/nope")
        self.assertEqual(status, 404)
        self.assertIn("Unknown", payload["error"])


if __name__ == "__main__":
    unittest.main()
