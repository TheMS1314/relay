# relay
Reliable webhook infrastructure for durable event ingestion, delivery, observability and recovery.

## Python services

The implementation uses FastAPI, PostgreSQL, RabbitMQ, SQLAlchemy, and Alembic. Start the local dependencies with `docker compose up -d postgres rabbitmq`, create a virtual environment, install `backend/requirements.txt`, and apply migrations with `PYTHONPATH=backend .venv/bin/alembic upgrade head`.

Run the API with `PYTHONPATH=backend .venv/bin/uvicorn app.main:app --app-dir backend --reload`. Run the publisher, worker, and lease recovery loop in separate processes with `PYTHONPATH=backend .venv/bin/python -m app.publisher`, `PYTHONPATH=backend .venv/bin/python -m app.worker`, and `PYTHONPATH=backend .venv/bin/python -m app.recovery`.

The default local PostgreSQL port is `55432` because many macOS installations already use port `5432`. The API token is `dev-token` for local development and must be replaced through environment configuration before deployment.

Known local limitations include the development bearer token, a single-node local RabbitMQ instance, and dashboard data that persists between test runs. Production should use managed secrets, HA PostgreSQL, RabbitMQ quorum replication, and a clean database.

Run the acceptance scenarios with `PYTHONPATH=backend .venv/bin/python scripts/acceptance_smoke.py` while the API, publisher, worker, and recovery processes are running. The script sends 100 events, exhausts retries for a failing simulator, restores it, and verifies replay recovery.

The demo walkthrough is in [DEMO.md](DEMO.md). Product decisions are in [PRODUCT.md](PRODUCT.md), the current architecture is in [ARCHITECTURE.md](ARCHITECTURE.md), and the detailed design is in [LLD.md](LLD.md).

## Render service mapping

Create a Web Service for the API with `uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port $PORT`. Create one Background Worker with `python -m app.run_workers`. Add a Render Postgres database and a managed RabbitMQ broker such as CloudAMQP. Set `DATABASE_URL`, `RABBITMQ_URL`, and `API_TOKEN` on both services. Run `alembic upgrade head` as the pre-deploy command for the API.
