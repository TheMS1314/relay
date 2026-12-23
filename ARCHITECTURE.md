# Architecture

```mermaid
flowchart LR
  S[Source app] -->|POST /ingest| API[Relay API]
  API --> DB[(SQLite event log)]
  DB --> W[Delivery worker]
  W --> D1[Destination A]
  W --> D2[Destination B]
  D1 --> DB
  D2 --> DB
  UI[Console] --> API
```

An accepted event is written to the event log before the API returns success. Each destination gets its own delivery row with a status, attempt count, response details, and next attempt time. The worker claims due deliveries, calls the destination, and records the result in the same database. A dashboard reads the event and attempt tables rather than inferred counters.

The data model has `events` for the immutable source payload and timestamps, `destinations` for configured receiving apps and simulator behavior, `deliveries` for the per-event/per-destination state, and `attempts` for the append-only delivery history. A unique key on `(event_id, destination_id)` prevents duplicate delivery records.

If the process crashes during delivery, the attempt remains in `processing` until its lease expires. The next worker pass marks it retryable and tries again. A destination can receive the same event twice after a crash between the remote side effect and our database write. Destination developers should use the stable event ID as an idempotency key.

One slow destination is isolated because workers select due deliveries independently and the simulator has a bounded request timeout. A slow call changes only that delivery row. The healthy destination gets its own worker slot and can complete immediately.

At 100 times the traffic, SQLite writes and the in-process worker are the first limits. I would move the event log to Postgres, put delivery jobs on a managed queue, shard work by destination, and keep the same event and delivery contracts. The UI would page over indexed event timestamps instead of loading the full log.
