# Demo plan

The five-minute demo follows one event through the complete recovery path.

1. Open the Relay dashboard and point out accepted events, delivery health, and the event stream.
2. Send a sample event and open its detail view.
3. Set the simulator to `Fail · 503 error`.
4. Send another event and show the delivery attempts and retry status.
5. Wait for terminal failure and open the dead-letter view.
6. Set the simulator to `Healthy · 200 OK`.
7. Replay the failed event and show the successful new attempt generation.
8. Explain the transactional outbox and the decision to acknowledge RabbitMQ only after the PostgreSQL outcome commits.
