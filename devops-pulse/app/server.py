"""DevOps Pulse — Zero-dependency Python microservice with health checks and Prometheus metrics."""

from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse


APP_NAME = "devops-pulse"
APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
ENVIRONMENT = os.getenv("APP_ENV", "development")


class AppState:
    """Thread-safe in-memory state for metrics and deployment tracking."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.start_time = time.monotonic()
        self.ready = True
        self.requests_total: dict[tuple[str, str, int], int] = {}
        self.request_duration_seconds_sum: float = 0.0
        self.request_duration_seconds_count: int = 0
        self.services: dict[str, dict[str, Any]] = {
            "auth-api": {
                "name": "auth-api",
                "status": "healthy",
                "version": "2.4.1",
                "owner": "platform-team",
            },
            "payments-worker": {
                "name": "payments-worker",
                "status": "healthy",
                "version": "1.9.0",
                "owner": "billing-team",
            },
            "notification-service": {
                "name": "notification-service",
                "status": "degraded",
                "version": "1.2.3",
                "owner": "growth-team",
            },
        }
        self.deployments: list[dict[str, Any]] = [
            {
                "id": "dep-1001",
                "service": "auth-api",
                "version": "2.4.1",
                "environment": ENVIRONMENT,
                "status": "succeeded",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        ]

    def record_request(self, method: str, path: str, status: int, duration: float) -> None:
        key = (method, path, status)
        with self._lock:
            self.requests_total[key] = self.requests_total.get(key, 0) + 1
            self.request_duration_seconds_sum += duration
            self.request_duration_seconds_count += 1

    def uptime_seconds(self) -> float:
        return round(time.monotonic() - self.start_time, 3)

    def add_deployment(self, service: str, version: str, environment: str | None = None) -> dict[str, Any]:
        with self._lock:
            dep_id = f"dep-{1001 + len(self.deployments)}"
            record = {
                "id": dep_id,
                "service": service,
                "version": version,
                "environment": environment or ENVIRONMENT,
                "status": "succeeded",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            self.deployments.append(record)
            if service in self.services:
                self.services[service]["version"] = version
                self.services[service]["status"] = "healthy"
            else:
                self.services[service] = {
                    "name": service,
                    "status": "healthy",
                    "version": version,
                    "owner": "unassigned",
                }
            return record

    def render_prometheus_metrics(self) -> str:
        with self._lock:
            lines = [
                "# HELP devops_pulse_uptime_seconds Application uptime in seconds.",
                "# TYPE devops_pulse_uptime_seconds gauge",
                f"devops_pulse_uptime_seconds {self.uptime_seconds():.3f}",
                "# HELP devops_pulse_ready Readiness state (1 = ready, 0 = not ready).",
                "# TYPE devops_pulse_ready gauge",
                f"devops_pulse_ready {1 if self.ready else 0}",
                "# HELP devops_pulse_deployments_total Total recorded deployments.",
                "# TYPE devops_pulse_deployments_total counter",
                f"devops_pulse_deployments_total {len(self.deployments)}",
                "# HELP devops_pulse_http_requests_total Total HTTP requests handled.",
                "# TYPE devops_pulse_http_requests_total counter",
            ]
            for (method, path, status), count in sorted(self.requests_total.items()):
                lines.append(
                    f'devops_pulse_http_requests_total{{method="{method}",path="{path}",status="{status}"}} {count}'
                )
            lines.extend(
                [
                    "# HELP devops_pulse_http_request_duration_seconds_sum Sum of request latencies in seconds.",
                    "# TYPE devops_pulse_http_request_duration_seconds_sum counter",
                    f"devops_pulse_http_request_duration_seconds_sum {self.request_duration_seconds_sum:.6f}",
                    "# HELP devops_pulse_http_request_duration_seconds_count Count of timed HTTP requests.",
                    "# TYPE devops_pulse_http_request_duration_seconds_count counter",
                    f"devops_pulse_http_request_duration_seconds_count {self.request_duration_seconds_count}",
                ]
            )
            return "\n".join(lines) + "\n"


def _normalize_path(raw_path: str) -> str:
    """Normalize dynamic path segments to keep Prometheus label cardinality bounded."""
    if re.fullmatch(r"/api/services/[A-Za-z0-9._-]+", raw_path):
        return "/api/services/:name"
    return raw_path


def make_handler(state: AppState) -> type[BaseHTTPRequestHandler]:
    """Create a request handler bound to the provided AppState."""

    class DevOpsPulseHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, payload: dict[str, Any]) -> int:
            body = json.dumps(payload, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return status

        def _send_text(self, status: int, body_text: str, content_type: str) -> int:
            body = body_text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return status

        def _read_json_body(self) -> dict[str, Any] | None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return None
            if length <= 0:
                return None
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
                return data if isinstance(data, dict) else None
            except (UnicodeDecodeError, json.JSONDecodeError):
                return None

        def do_GET(self) -> None:  # noqa: N802
            started = time.monotonic()
            parsed = urlparse(self.path)
            path = parsed.path
            status = HTTPStatus.NOT_FOUND

            try:
                if path == "/":
                    status = self._send_json(
                        HTTPStatus.OK,
                        {
                            "service": APP_NAME,
                            "version": APP_VERSION,
                            "environment": ENVIRONMENT,
                            "uptime_seconds": state.uptime_seconds(),
                            "endpoints": [
                                "/health",
                                "/ready",
                                "/metrics",
                                "/api/services",
                                "/api/services/<name>",
                                "/api/deployments",
                            ],
                        },
                    )
                elif path == "/health":
                    status = self._send_json(
                        HTTPStatus.OK,
                        {"status": "ok", "uptime_seconds": state.uptime_seconds()},
                    )
                elif path == "/ready":
                    code = HTTPStatus.OK if state.ready else HTTPStatus.SERVICE_UNAVAILABLE
                    status = self._send_json(
                        code,
                        {"status": "ready" if state.ready else "not_ready"},
                    )
                elif path == "/metrics":
                    status = self._send_text(
                        HTTPStatus.OK,
                        state.render_prometheus_metrics(),
                        "text/plain; version=0.0.4; charset=utf-8",
                    )
                elif path == "/api/services":
                    status = self._send_json(
                        HTTPStatus.OK,
                        {"services": list(state.services.values())},
                    )
                elif path.startswith("/api/services/"):
                    name = path.removeprefix("/api/services/").strip()
                    service = state.services.get(name)
                    if service is None:
                        status = self._send_json(
                            HTTPStatus.NOT_FOUND,
                            {"error": f"Service '{name}' not found"},
                        )
                    else:
                        status = self._send_json(HTTPStatus.OK, service)
                elif path == "/api/deployments":
                    status = self._send_json(
                        HTTPStatus.OK,
                        {"deployments": state.deployments},
                    )
                else:
                    status = self._send_json(
                        HTTPStatus.NOT_FOUND,
                        {"error": "Not found", "path": path},
                    )
            finally:
                state.record_request("GET", _normalize_path(path), int(status), time.monotonic() - started)

        def do_POST(self) -> None:  # noqa: N802
            started = time.monotonic()
            parsed = urlparse(self.path)
            path = parsed.path
            status = HTTPStatus.NOT_FOUND

            try:
                if path == "/api/deployments":
                    payload = self._read_json_body()
                    if not payload:
                        status = self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"error": "Invalid JSON request body"},
                        )
                        return
                    service = str(payload.get("service", "")).strip()
                    version = str(payload.get("version", "")).strip()
                    environment = payload.get("environment")
                    if not service or not version:
                        status = self._send_json(
                            HTTPStatus.BAD_REQUEST,
                            {"error": "Fields 'service' and 'version' are required"},
                        )
                        return
                    record = state.add_deployment(
                        service=service,
                        version=version,
                        environment=str(environment).strip() if environment else None,
                    )
                    status = self._send_json(HTTPStatus.CREATED, record)
                else:
                    status = self._send_json(
                        HTTPStatus.NOT_FOUND,
                        {"error": "Not found", "path": path},
                    )
            finally:
                state.record_request("POST", _normalize_path(path), int(status), time.monotonic() - started)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            if os.getenv("QUIET_LOGS", "0") == "1":
                return
            log_entry = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "level": "INFO",
                "service": APP_NAME,
                "message": format % args,
            }
            print(json.dumps(log_entry), flush=True)

    return DevOpsPulseHandler


def create_server(host: str = "0.0.0.0", port: int = 8080, state: AppState | None = None) -> ThreadingHTTPServer:
    """Instantiate the ThreadingHTTPServer without starting the loop."""
    app_state = state or AppState()
    handler = make_handler(app_state)
    return ThreadingHTTPServer((host, port), handler)


def main() -> None:
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8080"))
    server = create_server(host=host, port=port)
    print(
        json.dumps(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "level": "INFO",
                "service": APP_NAME,
                "message": f"Listening on http://{host}:{port} (env={ENVIRONMENT}, version={APP_VERSION})",
            }
        ),
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
