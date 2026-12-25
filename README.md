# Relay

Relay records incoming webhooks and tracks delivery to each receiving app. If Shipping is down when a customer pays, Orders can still process the payment. Once Shipping recovers, an operator can replay just its missing update.

[Live dashboard](https://ms-relay.up.railway.app/) · [Download walkthrough · 4:17](https://github.com/TheMS1314/relay/raw/refs/heads/main/demo/relay-demo.mp4) · [Video chapters and captions](DEMO.md) · [Product](PRODUCT.md) · [Architecture and diagram](ARCHITECTURE.md) · [Test results](TESTING.md)

## Try the hosted demo

Use the dashboard password supplied privately. Only use synthetic data. The workspace is shared.

1. In **Destinations**, leave Orders healthy and set Shipping to return 503.
2. From **Overview**, send a sample event. In **Events**, open the newest payment. Orders should be delivered while Shipping retries.
3. Restore Shipping for automatic recovery, or wait for five failed attempts, restore it and replay its entry in **Dead letters**. Confirm the original event now shows both successes and the prior failures.

## Run locally

Install Git and Docker with Compose v2. From a terminal, run the following commands. The examples use a POSIX shell.

```sh
git clone https://github.com/TheMS1314/relay.git
cd relay
docker compose up -d --build
docker compose ps
curl -fsS http://localhost:8000/health/ready
```

Wait for the API to return `{"status":"ready"}`. Compose runs migrations and starts PostgreSQL, RabbitMQ, FastAPI, the outbox publisher, the worker and lease recovery. Ports 8000, 55432, 5672 and 15672 must be available. No separate frontend build is required.

Open [localhost:8000](http://localhost:8000) with the **local-only** password `relay-local-dashboard-password-only`. The local API bearer token is `dev-token`. Keep the default Compose stack on a trusted development machine.

**A fresh database has no receivers.** Run this once to create the demo pair before sending events. The worker reaches the API by its Compose service name.

```sh
docker compose exec -T api python - <<'PY'
import httpx

with httpx.Client(base_url="http://localhost:8000",
                  headers={"Authorization": "Bearer dev-token"}) as api:
    existing = {d["name"] for d in api.get("/v1/destinations").raise_for_status().json()}
    for name in ("Orders simulator", "Shipping simulator"):
        if name in existing:
            continue
        url = "http://api:8000/simulate/"
        receiver = api.post("/v1/destinations", json={
            "name": name, "endpoint_url": url + "placeholder"
        }).raise_for_status().json()
        key = receiver["id"]
        api.patch("/v1/destinations/" + key, json={"endpoint_url": url + key}).raise_for_status()
        print(name, key)
PY
```

### Send an event

```sh
curl -i http://localhost:8000/v1/events \
  -H 'Authorization: Bearer dev-token' \
  -H 'Content-Type: application/json' \
  -d '{"source_id":"checkout","provider_event_id":"pay-001","event_type":"order.paid","payload":{"order_id":"demo-001"}}'
```

Expect **202 Accepted** and an `event_id`. Repeat the request to see `duplicate: true` with the same ID. Change `provider_event_id` for each new payment. Use the dashboard or [local API documentation](http://localhost:8000/docs) to inspect the event.

### Verify and stop

Run the acceptance script on an isolated local instance. It sends synthetic events to **all active destinations**, creates two test receivers and pauses those two when finished. On a clean instance, run it before adding the demo pair to reproduce the two-receiver benchmark.

```sh
docker compose exec -T api python -m pytest -q backend/tests
docker compose exec -T api python - < scripts/acceptance_smoke.py
docker compose exec -T -e RELAY_BURST_COUNT=200 api python - < scripts/acceptance_smoke.py
```

The script accepts `RELAY_URL`, `RELAY_TOKEN` and `RELAY_SIMULATOR_ORIGIN` overrides. For startup problems, check `docker compose logs migrate api worker publisher recovery`. Stop with `docker compose down`. Named volumes persist between runs.

## Deployment settings

[Compose](docker-compose.yml) provides the local defaults. For hosted use, configure secrets through the host. The [root Dockerfile](Dockerfile) runs migrations before starting the API. Run `python -m app.run_workers` as a separate, continuously running service for publishing, delivery and recovery.

| Variable | Where and why |
| --- | --- |
| `DATABASE_URL` | API, migrations and workers. Use PostgreSQL with the asyncpg driver. |
| `RABBITMQ_URL` | AMQP broker connection for background processes. |
| `API_TOKEN` | API client bearer secret. Keep separate from the dashboard password. |
| `DASHBOARD_PASSWORD` | API sign-in secret, at least 32 characters. Rotation invalidates sessions. |
| `DASHBOARD_SECURE_COOKIE` | Defaults to true. Disable only for local HTTP. |
| `SIMULATOR_TOKEN` | Dedicated simulator credential shared by API and worker. |
| `SIMULATOR_ORIGIN` | Worker’s trusted API origin for simulator requests. Compose uses `http://api:8000`. |
| `REQUEST_TIMEOUT_SECONDS` | Worker HTTP timeout, 10 seconds by default. |
| `ALLOW_PRIVATE_DESTINATIONS` | Defaults to true for development. Set to false on a public host to reject private addresses during destination validation. |
| `PORT` | Hosted API listening port, default 8000. |

## Assumptions and known limitations

- Senders retry if they miss acceptance. Only destinations active at ingestion receive a delivery. Events with zero destinations remain recorded.
- Delivery is at least once. Receivers must deduplicate on `X-Relay-Delivery-Id`. Strict ordering and provider-specific signature checks are outside this version.
- The event explorer filters loaded pages. Load more to search older records. Insights cover events received in the last 24 hours.
- The Railway demo uses single instances and depends on available credit. Readiness checks PostgreSQL. A ready API alone cannot prove workers are consuming jobs.

[AI work notes](ai/PROMPTS.md) · [Read the development conversation](ai/sessions/conversation.md) · [Submission checklist](SUBMISSION_CHECKLIST.md)
