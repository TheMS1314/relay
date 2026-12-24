# Relay demonstration

[Download the recorded demo](demo/relay-demo.webm). The 58-second recording uses a local Relay stack with two synthetic receivers and on-screen captions.

To repeat it on the live dashboard:

1. Sign in with the reviewer password. Open **Destinations** and confirm that Orders and Shipping are active.
2. Send a sample event from **Overview**. Open **Events** to see both receivers deliver.
3. In **Destinations**, switch Shipping to **Fail · 503 error** and send another event. Orders still delivers while Shipping retries.
4. After five failures, open **Dead letters**. Switch Shipping back to **Healthy · 200 OK**, then replay the failed delivery.
5. Open the event detail to confirm that Shipping is delivered and the old attempts are preserved.

The design decision to highlight is the PostgreSQL transaction that writes the event, delivery records, and outbox before returning acceptance. RabbitMQ handles dispatch, while PostgreSQL retains enough state to recover if the receiver or worker goes down.
