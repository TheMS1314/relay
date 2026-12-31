# Acceptance and regression tests

The [assignment](https://claude.ai/artifact/8h7M1G2kfbnVE1h3EXoQvF#6daf34a3-1c42) checks a 100-event burst within 10 seconds, failure and recovery, one healthy and one failing receiver on the same event, and usability on laptop and phone.

| Check | Observed result |
| --- | --- |
| Required burst with two destinations | 100 of 100 accepted in **0.395 s**. Retrieved all 100 records and verified delivery to both destinations for each event. |
| Larger burst with two destinations | 200 of 200 accepted in **0.763 s**. Retrieved all 200 records and verified delivery to both destinations for each event. |
| Outage and receiver isolation | A healthy destination delivered while the other received 503. Restoring the failed simulator led to automatic delivery on retry. |
| Terminal failures and replay | Three deliveries reached five failed attempts and became dead letters. One was replayed individually and the other two through bulk replay. All recovered and retained their previous attempts. |
| Slow receiver | The healthy receiver finished the same event before the slow receiver. |
| Durable restart | In an isolated stack, an accepted event remained pending with workers stopped, survived an API restart, then delivered after workers started. Delivery records and attempt history survived API and worker restarts. |
| Live Railway smoke | Verified API and database health, sign-in, token rotation, ingestion, idempotency, HTTP 503 retries, dead-letter replay, and a pre-release event still present after deployment. |
| Chrome | Fresh contexts at 1440 px and 390 px verified sign-in, chart controls, keyboard focus or touch, health refresh, event details, and sign-out. With the larger local dataset, Chrome showed 150 distinct paginated events, kept a search applied after refresh, and rendered the receiver response excerpt. |
| Unit tests | 10 passed. The suite covers response classification, recovery, URL validation, dashboard authentication, and simulator credential scope. |

The burst timings cover API ingestion. Delivery and persistence were verified separately. These are local acceptance measurements against PostgreSQL and RabbitMQ with synthetic receivers.

[Run the acceptance script](scripts/acceptance_smoke.py) against an isolated stack using the setup in [README.md](README.md). The script prints the measured duration and the verified counts as JSON.

## Pause and resume regression

Use a fresh, isolated Compose project with the default ports available. Start only the API and its dependencies. Wait for the readiness check to succeed before running the script.

```sh
docker compose -p relay-pause up -d --build api
curl -fsS --retry 15 --retry-connrefused --retry-delay 1 http://localhost:8000/health/ready
docker compose -p relay-pause exec -T -e SIMULATOR_ORIGIN=http://api:8000 api python - < scripts/pause_smoke.py
docker compose -p relay-pause exec -T -e SIMULATOR_ORIGIN=http://api:8000 api python - < scripts/lifecycle_smoke.py
docker compose -p relay-pause down
```

The script runs the publisher and worker functions directly against PostgreSQL and RabbitMQ to control when Pause occurs. It checks duplicate broker messages, a due retry, an unaffected receiver, repeated Resume, attempt history and a slow delivery already in progress.

The lifecycle test submits 16 simultaneous copies of one event, checks that slow requests do not overlap at a concurrency limit of one, replays a paused retry, and simulates a publisher completing after losing its lease. Both scripts require an isolated database and broker.
