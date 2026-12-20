"""Automated HTTP smoke test for post-deploy verification."""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request


def wait_for_health(base_url: str, retries: int, delay: float) -> None:
    url = f"{base_url.rstrip('/')}/health"
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                if resp.status == 200:
                    print(f"[PASS] /health ready on attempt {attempt}")
                    return
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt == retries:
                raise RuntimeError(f"Service failed health check after {retries} attempts: {exc}") from exc
            time.sleep(delay)


def run_checks(base_url: str) -> None:
    base = base_url.rstrip("/")

    with urllib.request.urlopen(f"{base}/ready", timeout=3) as resp:
        assert resp.status == 200, f"/ready returned {resp.status}"
        assert json.loads(resp.read().decode())["status"] == "ready"
    print("[PASS] /ready returned 200 ready")

    with urllib.request.urlopen(f"{base}/api/services", timeout=3) as resp:
        assert resp.status == 200, f"/api/services returned {resp.status}"
        data = json.loads(resp.read().decode())
        assert len(data["services"]) >= 1
    print(f"[PASS] /api/services returned {len(data['services'])} services")

    payload = json.dumps(
        {"service": "smoke-test-svc", "version": "1.0.1", "environment": "ci"}
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{base}/api/deployments",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=3) as resp:
        assert resp.status == 201, f"POST /api/deployments returned {resp.status}"
        created = json.loads(resp.read().decode())
        assert created["service"] == "smoke-test-svc"
    print(f"[PASS] POST /api/deployments created {created['id']}")

    with urllib.request.urlopen(f"{base}/metrics", timeout=3) as resp:
        assert resp.status == 200, f"/metrics returned {resp.status}"
        metrics = resp.read().decode()
        assert "devops_pulse_http_requests_total" in metrics
        assert "devops_pulse_deployments_total" in metrics
    print("[PASS] /metrics exposes Prometheus counters")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run smoke tests against DevOps Pulse")
    parser.add_argument("--url", default="http://127.0.0.1:8080", help="Base URL of running server")
    parser.add_argument("--retries", type=int, default=10, help="Health check retry count")
    parser.add_argument("--delay", type=float, default=0.5, help="Delay between retries in seconds")
    args = parser.parse_args()

    wait_for_health(args.url, retries=args.retries, delay=args.delay)
    run_checks(args.url)
    print("All smoke checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
