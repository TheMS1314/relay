# Relay architecture

```mermaid
flowchart LR
  Source[Source application] --> API[FastAPI replicas]
  API --> DB[(PostgreSQL)]
  DB --> Outbox[Transactional outbox]
  Outbox --> Publisher[Outbox publishers]
  Publisher --> MQ[RabbitMQ quorum queues]
  MQ --> Workers[Delivery workers]
  Workers --> Destinations[Destination applications]
  Workers --> DB
  Scheduler[Lease recovery and retry scheduler] --> DB
  Dashboard[Operations dashboard] --> API
```

Relay accepts webhook events durably, fans them out independently, records every attempt, retries transient failures, and exposes manual recovery.

## Durable acceptance

FastAPI validates the source token, provider event ID, event type, and JSON payload. PostgreSQL stores the event, one delivery row per active destination, and one outbox row per delivery in a single transaction. The API returns `202 Accepted` only after the transaction commits.

The unique key `(source_id, provider_event_id)` makes provider retries idempotent. Events remain immutable after acceptance.

## Delivery pipeline

Outbox publishers claim pending rows with leases and `FOR UPDATE SKIP LOCKED`. Each message contains the stable outbox ID, delivery ID, event ID, destination ID, and replay generation. RabbitMQ uses durable quorum queues with persistent messages, publisher confirms, manual acknowledgements, bounded prefetch, and dead-letter routing.

Workers claim a delivery lease, send the event with the stable delivery ID, classify the response, persist the attempt and delivery state in PostgreSQL, then acknowledge RabbitMQ. A worker crash before acknowledgement causes redelivery. Attempt uniqueness and lease tokens prevent duplicate state.

## Retry and recovery

The system retries `408`, `429`, `5xx`, timeouts, and network errors with exponential backoff and jitter. Most other `4xx` responses become terminal failures. Exhausted messages are recorded in the dead-letter table and routed through RabbitMQ dead-letter queues.

The recovery process reclaims expired delivery leases and creates new outbox work. Manual replay increments the replay generation and preserves all prior attempts.

## Scaling and failure isolation

API replicas, publishers, workers, and the dashboard scale independently. Each destination has its own routing key and queue. Worker concurrency limits prevent a slow destination from consuming the entire worker pool. Queue versioning allows broker arguments to change through a safe migration.

PostgreSQL remains the source of truth. RabbitMQ transports work and provides backpressure. At larger destination counts, queues can be sharded with fair scheduling.

## Guarantees

- Durable acceptance before the provider receives `2xx`
- At-least-once delivery
- Receiver idempotency through stable delivery IDs
- Independent destination fan-out
- Inspectable attempt history
- Replayable terminal failures
- Lease-based worker crash recovery
