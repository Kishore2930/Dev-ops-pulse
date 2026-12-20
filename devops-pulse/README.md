# DevOps Pulse

A working, zero-dependency DevOps reference project featuring a containerized Python microservice, Prometheus metrics, automated unit and smoke tests, Docker Compose observability, Kubernetes manifests with HPA and probes, and a GitHub Actions CI/CD pipeline.

## Quick Start (No External Dependencies)

Requires only **Python 3.11+**.

1. **Run unit and integration tests**
   ```bash
   QUIET_LOGS=1 python3 -m unittest discover -s tests -v
   ```
2. **Start the server locally**
   ```bash
   python3 -m app.server
   ```
3. **Run the automated smoke test in another terminal**
   ```bash
   python3 scripts/smoke_test.py --url http://127.0.0.1:8080
   ```

## API Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Service metadata and endpoint index |
| `GET` | `/health` | Liveness probe (`200 OK`) |
| `GET` | `/ready` | Readiness probe (`200 OK` / `503 Service Unavailable`) |
| `GET` | `/metrics` | Prometheus text exposition metrics |
| `GET` | `/api/services` | List tracked services and their statuses |
| `GET` | `/api/services/<name>` | Fetch a single service record |
| `GET` | `/api/deployments` | List recorded deployments |
| `POST` | `/api/deployments` | Record a deployment (`{"service": "...", "version": "...", "environment": "..."}`) |

## Container Stack (App + Prometheus)

```bash
docker compose up --build -d
```

- Microservice: `http://localhost:8080`
- Prometheus UI: `http://localhost:9090`

## Kubernetes Deployment

```bash
kubectl apply -f k8s/deployment.yaml
```

Includes a `ConfigMap`, a 2-replica non-root `Deployment` with zero-downtime rolling updates and liveness/readiness probes, a `ClusterIP` `Service`, and a CPU-based `HorizontalPodAutoscaler` (2 to 6 replicas).

## CI/CD Pipeline

`.github/workflows/ci-cd.yml` runs on pushes and pull requests to `main`:

1. Python syntax verification (`compileall`)
2. Unit and integration tests (`unittest`)
3. Live HTTP smoke test (`scripts/smoke_test.py`)
4. Docker image build and container smoke test
5. Trivy vulnerability scan (`HIGH` and `CRITICAL`)

## Repository Layout

```text
devops-pulse/
├── app/
│   ├── __init__.py
│   └── server.py
├── tests/
│   └── test_server.py
├── scripts/
│   └── smoke_test.py
├── k8s/
│   └── deployment.yaml
├── monitoring/
│   └── prometheus.yml
├── .github/workflows/
│   └── ci-cd.yml
├── Dockerfile
├── docker-compose.yml
├── Makefile
└── README.md
```
