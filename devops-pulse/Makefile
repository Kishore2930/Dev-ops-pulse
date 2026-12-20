.PHONY: run test lint smoke docker-build docker-up docker-down k8s-apply

run:
	python3 -m app.server

test:
	QUIET_LOGS=1 python3 -m unittest discover -s tests -v

lint:
	python3 -m compileall -q app tests scripts

smoke:
	python3 scripts/smoke_test.py --url http://127.0.0.1:8080

docker-build:
	docker build -t devops-pulse:1.0.0 .

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down

k8s-apply:
	kubectl apply -f k8s/deployment.yaml
