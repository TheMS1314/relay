# Relay low-level design

This document turns the approved HLD into implementation contracts. The design targets a small production-shaped system that can demonstrate durable ingestion, independent fan-out, recovery, and horizontal scaling.

## System invariants

1. An ingestion request returns `2xx` only after the event, its delivery rows, and its outbox rows commit in one PostgreSQL transaction.
2. Events are immutable after acceptance.
3. There is one logical delivery per `(event_id, destination_id)`.
4. Attempts are append-only and uniquely identified by `(delivery_id, replay_generation, attempt_number)`.
5. A worker acknowledges RabbitMQ only after PostgreSQL commits the delivery outcome.
6. Unacknowledged jobs can be redelivered safely.
7. Delivery is at least once. Receivers use the stable delivery ID for idempotency.
8. A lease token prevents an expired worker from overwriting a newer worker’s state.
9. One destination’s concurrency and failures cannot consume another destination’s capacity.
10. Every terminal failure remains visible and replayable from the dashboard.

## Reliability guarantees

Relay guarantees durable acceptance, at-least-once delivery, retry recovery, destination isolation, and inspectable attempt history. It does not promise exactly-once remote side effects because an HTTP receiver can process a request before Relay records the response.

## PostgreSQL schema

### `events`

- `id UUID PRIMARY KEY`
- `source_id TEXT NOT NULL`
- `provider_event_id TEXT NOT NULL`
- `event_type TEXT NOT NULL`
- `payload JSONB NOT NULL`
- `received_at TIMESTAMPTZ NOT NULL`
- `created_at TIMESTAMPTZ NOT NULL`
- unique `(source_id, provider_event_id)`

### `destinations`

- `id UUID PRIMARY KEY`
- `name TEXT NOT NULL`
- `endpoint_url TEXT NOT NULL`
- `auth_config BYTEA or encrypted JSONB`
- `status TEXT NOT NULL`
- `concurrency_limit INTEGER NOT NULL`
- `created_at TIMESTAMPTZ NOT NULL`

### `deliveries`

- `id UUID PRIMARY KEY`
- `event_id UUID REFERENCES events(id)`
- `destination_id UUID REFERENCES destinations(id)`
- `status TEXT NOT NULL`
- `replay_generation INTEGER NOT NULL DEFAULT 0`
- `attempt_count INTEGER NOT NULL DEFAULT 0`
- `next_attempt_at TIMESTAMPTZ NOT NULL`
- `lease_token UUID`
- `lease_until TIMESTAMPTZ`
- `last_response_code INTEGER`
- `last_error TEXT`
- `updated_at TIMESTAMPTZ NOT NULL`
- unique `(event_id, destination_id)`

### `delivery_attempts`

- `id UUID PRIMARY KEY`
- `delivery_id UUID REFERENCES deliveries(id)`
- `replay_generation INTEGER NOT NULL`
- `attempt_number INTEGER NOT NULL`
- `started_at TIMESTAMPTZ NOT NULL`
- `finished_at TIMESTAMPTZ`
- `outcome TEXT NOT NULL`
- `response_code INTEGER`
- `response_body_excerpt TEXT`
- `error_code TEXT`
- unique `(delivery_id, replay_generation, attempt_number)`

### `outbox_messages`

- `id UUID PRIMARY KEY`
- `delivery_id UUID REFERENCES deliveries(id)`
- `kind TEXT NOT NULL`
- `status TEXT NOT NULL`
- `available_at TIMESTAMPTZ NOT NULL`
- `lease_token UUID`
- `lease_until TIMESTAMPTZ`
- `published_at TIMESTAMPTZ`
- `created_at TIMESTAMPTZ NOT NULL`

Indexes cover event time, delivery status plus `next_attempt_at`, outbox status plus `available_at`, and lease expiration.

## State machines

### Delivery

```text
pending → processing → delivered
                  ├→ retrying → processing
                  └→ failed → replaying → processing
```

### Outbox

```text
pending → publishing → published
                  └→ pending
```

### Retry policy

- Retry `408`, `429`, `5xx`, timeouts, and network failures.
- Honor `Retry-After` when valid.
- Use exponential backoff with jitter.
- Treat most other `4xx` responses as permanent failures.
- Move exhausted jobs to terminal failed state and the dead-letter flow.

## Ingestion flow

1. FastAPI authenticates the source and validates payload size and shape.
2. The service starts a transaction.
3. It inserts the event using the provider idempotency key.
4. Duplicate provider events return the existing event ID without creating new deliveries.
5. It resolves active destinations and inserts one delivery and one outbox row per destination.
6. The transaction commits.
7. FastAPI returns `202 Accepted` with the event ID.

PostgreSQL is chosen as the acceptance boundary because it can atomically own the event, delivery state, and outbox records. A distributed transaction across PostgreSQL and RabbitMQ would increase failure modes and operational cost.

## Outbox publisher

Publishers claim pending rows with `FOR UPDATE SKIP LOCKED` and a lease. Each job contains the outbox ID, delivery ID, event ID, destination ID, replay generation, and stable delivery ID.

The publisher sends persistent messages through a direct exchange using the destination routing key. It waits for a RabbitMQ publisher confirm before marking the outbox row published. An uncertain confirm causes a republish. Duplicate publication is expected and handled by worker idempotency.

RabbitMQ is chosen because durable queues, manual acknowledgements, publisher confirms, consumer prefetch, and dead-letter routing match webhook delivery. Kafka would add operational overhead and requires more application code for delayed retries. Redis queues would be simpler, but PostgreSQL remains authoritative and RabbitMQ gives clearer broker durability semantics for this design.

## RabbitMQ topology

```text
relay.events direct exchange
  ├── destination.<id> quorum queue
  ├── destination.<id> quorum queue
  └── relay.dead-letter exchange → relay.dlq
```

Each destination queue is durable with persistent messages. Workers use manual acknowledgements and bounded prefetch. Workers lock the destination and check its processing count against its concurrency limit before claiming. Waiting consumers release their database connections between checks.

## Worker flow

1. Consume a message.
2. Load the delivery and acquire a lease with a new lease token.
3. Return success for a previously committed attempt that matches the job generation.
4. Send the HTTP request with the stable delivery ID, timeout, authentication, and correlation ID.
5. Classify the response.
6. In one database transaction, append the attempt and update delivery status, retry time, response data, and lease state.
7. Acknowledge RabbitMQ after the transaction commits.
8. Leave the message unacknowledged when the worker crashes or the database commit fails.

The worker never acknowledges before durable outcome storage. A redelivered job cannot create duplicate state because the attempt key and lease token are checked in PostgreSQL.

## Replay and recovery

Manual replay increments `replay_generation`, clears terminal delivery error fields, creates a pending outbox row, and leaves the original attempts intact. Bulk replay performs the same operation in batches.

The scheduler finds due retries and expired leases using indexed queries. It creates outbox rows in PostgreSQL transactions. A separate dead-letter flow records exhausted or permanent failures and exposes them for manual review.

## API contracts

- `POST /v1/events` accepts a source ID, provider event ID, event type, and JSON payload.
- `GET /v1/events` provides cursor pagination and filters by status, source, type, and time.
- `GET /v1/events/{event_id}` returns the event, deliveries, and attempts.
- `POST /v1/events/{event_id}/replay` replays unfinished or failed deliveries.
- `POST /v1/replays` starts a bounded bulk replay.
- `GET /v1/destinations` lists destination health and configuration summaries.
- `POST /v1/destinations` creates a destination.
- `PATCH /v1/destinations/{destination_id}` changes destination state and limits.
- `POST /v1/simulator/{destination_id}/mode` sets success, fail, or slow behavior.
- `GET /health/live` checks process health.
- `GET /health/ready` checks PostgreSQL and RabbitMQ readiness.

Management endpoints require authentication. Ingestion authentication uses a source token or signature configuration.

## Acceptance tests before implementation

1. Send 100 events within 10 seconds and verify every accepted event has persisted delivery rows.
2. Submit the same provider event ID repeatedly and verify one event is stored.
3. Crash a worker after the destination responds and before RabbitMQ acknowledgement. Verify safe redelivery and idempotent attempt state.
4. Make one destination fail and verify another destination continues delivering.
5. Make one destination slow and verify bounded concurrency protects other destinations.
6. Exhaust retries and verify a visible failed state plus dead-letter record.
7. Replay one failed event and verify a new replay generation preserves prior attempts.
8. Interrupt the outbox publisher before and after publisher confirmation. Verify no accepted delivery disappears.
9. Expire a worker lease and verify another worker reclaims the delivery.
10. Verify cursor pagination over hundreds of events and attempts.
11. Verify SSRF protections reject loopback, link-local, and private destination URLs.
12. Verify the dashboard works on laptop, phone, and keyboard-only navigation.

## Deployment constraints

Before implementation, confirm the host supports:

- A continuously running FastAPI service
- A continuously running worker service
- A continuously running RabbitMQ instance or managed broker
- PostgreSQL connection pooling and backups
- Persistent volumes or managed durability for RabbitMQ
- Health checks and restart policies
- Environment secrets without committing credentials
- Enough memory for PostgreSQL and RabbitMQ quorum replication

Local development uses Docker Compose with PostgreSQL, RabbitMQ, API, publisher, worker, scheduler, and frontend services. Production may run the API and workers as separate horizontally scalable services.

## Major tradeoffs

- PostgreSQL is the source of truth because durable acceptance and inspectable history matter more than minimizing database work.
- RabbitMQ is the broker because acknowledgement and routing semantics match the delivery workflow.
- The transactional outbox avoids a distributed transaction while preserving accepted work.
- At-least-once delivery is explicit because exactly-once remote side effects cannot be guaranteed over HTTP.
- Per-destination queues improve failure isolation and cost more broker resources. Queue sharding remains the scale path for many destinations.
- PostgreSQL retry scheduling keeps retry state queryable and avoids dependence on broker-specific delayed-message plugins.
