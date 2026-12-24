# Relay architecture

    source → FastAPI → PostgreSQL transaction → HTTP 202
                         │
                         ├─ event + one delivery per active destination
                         └─ outbox rows → publisher confirms → RabbitMQ destination queues
                                                                  │
                         PostgreSQL ← attempt + outcome ← worker → receiver
                             │                              │
                           dashboard                     broker ACK after commit

PostgreSQL holds immutable events, destinations, delivery state, delivery attempts, the outbox, and dead letters. FastAPI uses a unique source ID and provider event ID pair for source idempotency. It commits the event, fan-out, and outbox together before returning HTTP 202. An unreachable ingest API cannot accept an event. The source must retry until it receives acceptance.

The publisher leases outbox rows with SKIP LOCKED. RabbitMQ transports persistent jobs, partitioned by destination, with publisher confirms and manual acknowledgements. A publish that succeeds before its outbox row is marked published can be repeated. The worker checks the delivery state and replay generation before taking a lease.

If a worker crashes before saving the outcome, its broker message may redeliver. If the lease is still active, duplicate workers skip it. The recovery loop creates a new outbox job when the lease expires. If the receiver processed the request before the worker crashed, another HTTP call is possible. Receivers should deduplicate effects using the stable X-Relay-Delivery-Id, ideally in the same transaction as the side effect. Prior attempts remain visible across manual replay.

A slow destination has its own queue and consumer. HTTP calls are asynchronous, with a request timeout and bounded broker prefetch. Transient failures use exponential backoff with up to five attempts, then move to the recovery queue. The deployment runs one worker replica. The destination concurrency setting is recorded, while broker prefetch is the current execution bound.

At 100× traffic, PostgreSQL write amplification from event fan-out and per-attempt history is the first bottleneck I would measure. I would monitor outbox age, write latency, and queue depth before adding replicas, use batched outbox writes and indexes informed by query plans, and separate worker capacity by receiver workload. The Railway deployment demonstrates durable recovery using single database and broker instances.
