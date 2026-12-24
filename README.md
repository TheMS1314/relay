# relay
Reliable webhook infrastructure for durable event ingestion, delivery, observability and recovery.

## Run locally

Run `docker compose up --build`, then open [http://localhost:8000](http://localhost:8000). Compose applies migrations and starts the API, PostgreSQL, RabbitMQ, publisher, worker, and lease recovery process. The local dashboard password is `relay-local-dashboard-password-only` and the local API token is `dev-token`. PostgreSQL is mapped to port 55432.

For a direct Python setup, create a virtual environment, install `backend/requirements.txt`, and start PostgreSQL and RabbitMQ with `docker compose up -d postgres rabbitmq`. Set the variables below, apply `PYTHONPATH=backend .venv/bin/alembic upgrade head`, and start `.venv/bin/uvicorn app.main:app --app-dir backend` and `PYTHONPATH=backend .venv/bin/python -m app.run_workers`.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection URL |
| `RABBITMQ_URL` | RabbitMQ connection URL |
| `API_TOKEN` | Bearer credential for API clients |
| `DASHBOARD_PASSWORD` | Dashboard sign-in password, at least 32 characters |
| `DASHBOARD_SECURE_COOKIE` | Keep enabled on HTTPS hosts. Set to false for direct local HTTP development |
| `SIMULATOR_TOKEN` | Separate shared simulator credential on API and worker |
| `SIMULATOR_ORIGIN` | Exact simulator API origin trusted by the worker. Compose uses `http://api:8000` |
| `REQUEST_TIMEOUT_SECONDS` | Receiver HTTP timeout. Defaults to 10 seconds |
| `ALLOW_PRIVATE_DESTINATIONS` | Allows local simulator URLs in development. Disabled on the public demo |

## Tests and demo

- Run the unit suite with `PYTHONPATH=backend .venv/bin/python -m pytest -q backend/tests`.
- With an isolated Compose stack running, run `.venv/bin/python scripts/acceptance_smoke.py`. This creates and pauses two synthetic destinations and verifies the 100-event burst, automatic and manual recovery, and receiver isolation. Set `RELAY_BURST_COUNT=200` for the larger run. Set `RELAY_URL`, `RELAY_TOKEN`, and `RELAY_SIMULATOR_ORIGIN` when your local settings differ.
- See the measured runs in [TESTING.md](TESTING.md), the [video and walkthrough](DEMO.md), and the [submission checklist](SUBMISSION_CHECKLIST.md).

## Known limitations

Ingestion is durable once Relay accepts an event. Providers must retry when the ingestion endpoint itself is unavailable. Delivery is at least once, so receivers should deduplicate on the stable delivery ID. The hosted demo uses a single PostgreSQL instance and a single RabbitMQ node, and its access depends on Railway availability and credit. The event explorer filters loaded events. New pages can be loaded without losing already loaded results.

## Hosted configuration

Set `DATABASE_URL` and `RABBITMQ_URL` on the API and worker. Configure distinct, randomly generated `API_TOKEN` and `DASHBOARD_PASSWORD` secrets on the API, and leave secure cookies enabled. The dashboard password must be at least 32 characters. Share it with reviewers using a private channel. API clients use the API token as a bearer credential. Rotating the dashboard password invalidates its existing sessions.

If using Relay's built-in HTTP simulator, configure a separate shared `SIMULATOR_TOKEN` on both services and set `SIMULATOR_ORIGIN` on the worker to the exact trusted API origin in those simulator URLs. The worker only sends this token to the matching simulator endpoint. Run `python -m app.run_workers` on the worker and apply Alembic migrations before starting the API.
