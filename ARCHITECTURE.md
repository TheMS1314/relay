# How Relay delivers an event

**HTTP 202 means Relay has recorded the event.** Each receiving app gets an independent delivery. A sender that misses the response can retry with the same source and provider event ID.

```mermaid
flowchart TD
    S[Sender] -->|POST /v1/events| A[FastAPI]
    A -->|One transaction| DB[(PostgreSQL)]
    DB -->|Commit succeeds| A
    A -->|202 Accepted| S
    DB -->|Due outbox rows| P[Publisher]
    P -->|Persistent jobs with confirms| Q[RabbitMQ]
    Q -->|Orders queue| W[Async worker]
    Q -->|Shipping queue| W
    W -->|HTTP POST with stable delivery ID| R[Receiving apps]
    R -->|Response or timeout| W
    W -->|Save attempt and outcome| DB
    W -.->|ACK or reject after commit| Q
    D[Dashboard] -->|Inspect or replay via FastAPI| A
```

[Open the original Excalidraw design](docs/relay-hld.png) · [Editable drawing](docs/relay-hld.excalidraw)

The drawing includes production goals such as a replicated broker, signature verification and rate limiting. The diagram above shows the implemented path. Railway runs one worker replica, one PostgreSQL instance and one broker.

## What survives a crash

[PostgreSQL](backend/app/models.py) enforces one event per `(source_id, provider_event_id)` and one delivery per event and active destination. The [API](backend/app/main.py) writes the event, deliveries and outbox rows together. A delivery owns attempts keyed by replay generation and attempt number. A terminal failure adds a dead letter. Replay retires outstanding outbox rows, clears the prior response and starts a new generation. Earlier attempts remain visible.

| Interruption | Recovery |
| --- | --- |
| Broker unavailable after commit | The [publisher](backend/app/publisher.py) reclaims expired leases. A lost confirmation can cause another publish. Only the current lease owner can confirm or release the row. Workers check generation, state and due time under a row lock. |
| Receiver paused | The publisher skips paused receivers. Before claiming a queued job, the worker locks the destination with `FOR NO KEY UPDATE`. If paused, it commits pending outbox work before acknowledging RabbitMQ. Resume makes due work eligible again. |
| Worker dies during HTTP | [Recovery](backend/app/recovery.py) requeues work after the 60-second lease expires. The old worker cannot overwrite a newer lease. |
| Receiver acts before the worker saves success | The request can arrive twice. Record `X-Relay-Delivery-Id` under a unique constraint in the same transaction as the business change. Return 2xx for an already processed ID. |

## Isolation and scaling

I chose RabbitMQ for per-destination queues and individual acknowledgements. Kafka’s retained log would duplicate part of the history PostgreSQL already provides. The cost is a queue and consumer per destination.

The [worker](backend/app/worker.py) uses asynchronous HTTP, a 10-second default timeout and prefetch of 20 per consumer. Workers serialize claims per receiver using a short PostgreSQL row lock and count processing deliveries across replicas. When the limit is reached, the worker waits with bounded backoff outside the transaction and rechecks Pause before claiming. Lowering the limit lets existing requests finish. This adds a database query per claim and a slow receiver can still contend for shared resources. Timeouts, transport errors, 408, 429 and 5xx retry after 2, 4, 8 and 16 seconds. Other non-2xx responses fail immediately. The worker commits the outcome and any scheduled retry before acknowledging, or rejects terminal jobs after recording the dead letter.

At **100× traffic**, I expect PostgreSQL writes to become the first bottleneck as destinations and attempts multiply. I would measure commit latency, oldest pending outbox age and queue depth, then batch writes, index slow queries and isolate busy destinations on separate workers. The [burst tests](TESTING.md) measure acceptance at demo scale.
