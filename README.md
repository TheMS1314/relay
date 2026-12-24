# relay
Reliable webhook infrastructure for durable event ingestion, delivery, observability and recovery.

## Python services

The implementation uses FastAPI, PostgreSQL, RabbitMQ, SQLAlchemy, and Alembic. Start the local dependencies with `docker compose up -d postgres rabbitmq`, create a virtual environment, install `backend/requirements.txt`, and apply migrations with `PYTHONPATH=backend .venv/bin/alembic upgrade head`.

Run the API with `PYTHONPATH=backend .venv/bin/uvicorn app.main:app --app-dir backend --reload`. Run the publisher, worker, and lease recovery loop in separate processes with `PYTHONPATH=backend .venv/bin/python -m app.publisher`, `PYTHONPATH=backend .venv/bin/python -m app.worker`, and `PYTHONPATH=backend .venv/bin/python -m app.recovery`.

The default local PostgreSQL port is `55432` because many macOS installations already use port `5432`. The Compose API at `http://localhost:8000` uses `dev-token` for API calls and `relay-local-dashboard-password-only` for dashboard sign-in. If running the services directly, set `API_TOKEN`, `DASHBOARD_PASSWORD`, and `DASHBOARD_SECURE_COOKIE=false` in your local environment. Set the same `SIMULATOR_TOKEN` on the API and worker, and set the worker's `SIMULATOR_ORIGIN` to the API origin used by the simulator URLs.

Known local limitations include the development bearer token, a single-node local RabbitMQ instance, and dashboard data that persists between test runs. Production should use managed secrets, HA PostgreSQL, RabbitMQ quorum replication, and a clean database.

Run the acceptance scenarios with `PYTHONPATH=backend .venv/bin/python scripts/acceptance_smoke.py` while the API, publisher, worker, and recovery processes are running. The script sends 100 events, exhausts retries for a failing simulator, restores it, and verifies replay recovery.

The demo walkthrough is in [DEMO.md](DEMO.md). Product decisions are in [PRODUCT.md](PRODUCT.md), the current architecture is in [ARCHITECTURE.md](ARCHITECTURE.md), and the detailed design is in [LLD.md](LLD.md).

## Hosted configuration

Set `DATABASE_URL` and `RABBITMQ_URL` on the API and worker. Configure distinct, randomly generated `API_TOKEN` and `DASHBOARD_PASSWORD` secrets on the API, and leave secure cookies enabled. The dashboard password must be at least 32 characters. Share it with reviewers using a private channel. API clients use the API token as a bearer credential. Rotating the dashboard password invalidates its existing sessions.

If using Relay's built-in HTTP simulator, configure a separate shared `SIMULATOR_TOKEN` on both services and set `SIMULATOR_ORIGIN` on the worker to the exact trusted API origin in those simulator URLs. The worker only sends this token to the matching simulator endpoint. Run `python -m app.run_workers` on the worker and apply Alembic migrations before starting the API.
