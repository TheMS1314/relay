# relay
Reliable webhook infrastructure for durable event ingestion, delivery, observability and recovery.

## Python services

The implementation uses FastAPI, PostgreSQL, RabbitMQ, SQLAlchemy, and Alembic. Start the local dependencies with `docker compose up -d postgres rabbitmq`, create a virtual environment, install `backend/requirements.txt`, and apply migrations with `PYTHONPATH=backend .venv/bin/alembic upgrade head`.

Run the API with `PYTHONPATH=backend .venv/bin/uvicorn app.main:app --app-dir backend --reload`. Run the publisher, worker, and lease recovery loop in separate processes with `PYTHONPATH=backend .venv/bin/python -m app.publisher`, `PYTHONPATH=backend .venv/bin/python -m app.worker`, and `PYTHONPATH=backend .venv/bin/python -m app.recovery`.

The default local PostgreSQL port is `55432` because many macOS installations already use port `5432`. The API token is `dev-token` for local development and must be replaced through environment configuration before deployment.

Run the acceptance scenarios with `PYTHONPATH=backend .venv/bin/python scripts/acceptance_smoke.py` while the API, publisher, worker, and recovery processes are running. The script sends 100 events, exhausts retries for a failing simulator, restores it, and verifies replay recovery.
