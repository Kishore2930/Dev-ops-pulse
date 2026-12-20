"""Unit and integration tests for the DevOps Pulse microservice."""

from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request

from app.server import AppState, create_server


class TestDevOpsPulseServer(unittest.TestCase):
    def setUp(self) -> None:
        self.state = AppState()
        self.server = create_server(host="127.0.0.1", port=0, state=self.state)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def _get(self, path: str) -> tuple[int, str, dict[str, str]]:
        url = f"{self.base_url}{path}"
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                return resp.status, resp.read().decode("utf-8"), dict(resp.headers)
        except urllib.error.HTTPError as err:
            return err.code, err.read().decode("utf-8"), dict(err.headers)

    def _post_json(self, path: str, payload: dict) -> tuple[int, dict]:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_root_returns_metadata(self) -> None:
        status, body, _ = self._get("/")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["service"], "devops-pulse")
        self.assertIn("/metrics", data["endpoints"])

    def test_health_and_readiness_probes(self) -> None:
        status, body, _ = self._get("/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "ok")

        status, body, _ = self._get("/ready")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "ready")

        self.state.ready = False
        status, body, _ = self._get("/ready")
        self.assertEqual(status, 503)
        self.assertEqual(json.loads(body)["status"], "not_ready")

    def test_services_list_and_lookup(self) -> None:
        status, body, _ = self._get("/api/services")
        self.assertEqual(status, 200)
        services = json.loads(body)["services"]
        self.assertGreaterEqual(len(services), 3)

        status, body, _ = self._get("/api/services/auth-api")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["name"], "auth-api")

        status, _, _ = self._get("/api/services/does-not-exist")
        self.assertEqual(status, 404)

    def test_create_deployment_updates_service(self) -> None:
        status, created = self._post_json(
            "/api/deployments",
            {"service": "notification-service", "version": "1.3.0", "environment": "staging"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(created["version"], "1.3.0")
        self.assertEqual(created["environment"], "staging")

        status, body, _ = self._get("/api/services/notification-service")
        self.assertEqual(status, 200)
        svc = json.loads(body)
        self.assertEqual(svc["version"], "1.3.0")
        self.assertEqual(svc["status"], "healthy")

    def test_create_deployment_validation(self) -> None:
        status, err = self._post_json("/api/deployments", {"service": "only-service"})
        self.assertEqual(status, 400)
        self.assertIn("required", err["error"])

    def test_prometheus_metrics_exposition(self) -> None:
        self._get("/health")
        self._get("/api/services/auth-api")
        status, body, headers = self._get("/metrics")
        self.assertEqual(status, 200)
        self.assertIn("text/plain", headers.get("Content-Type", ""))
        self.assertIn("devops_pulse_uptime_seconds", body)
        self.assertIn('path="/health"', body)
        self.assertIn('path="/api/services/:name"', body)


if __name__ == "__main__":
    unittest.main()
