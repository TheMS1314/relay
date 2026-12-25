# Relay walkthrough

[Download the video · 4:17](https://github.com/TheMS1314/relay/raw/refs/heads/main/demo/relay-demo.mp4) · [MP4 in this repository](demo/relay-demo.mp4) · [English captions](demo/relay-demo.srt)

Meer Patel (MS) · Dashboard footage from a local Relay stack with synthetic data. The walkthrough combines recorded screens, animated diagrams and narration generated with ElevenLabs.

| Start | What to look for |
| --- | --- |
| 0:04 | A paid order reaches Orders while Shipping is unavailable. |
| 0:32 | One sample event adds two deliveries. |
| 1:04 | The same event shows HTTP 200 and HTTP 503 side by side. |
| 1:38 | Retries slow down before the fifth unsuccessful attempt. |
| 1:52 | Restore Shipping, replay one dead letter and inspect the saved history. |
| 2:27 | Compare local ingestion times for 100 and 200 events. |
| 2:51 | Follow the commit, broker handoff and possible duplicate after a crash. |

## Repeat the recovery

1. Sign in to the [hosted dashboard](https://ms-relay.up.railway.app/) with the separately supplied password. For a fresh local instance, [create the simulators](README.md#run-locally) first.
2. Under **Destinations**, confirm Orders and Shipping are active and healthy. Use **Overview → Send sample event**, then open the newest event in **Events**. Expect two successful deliveries.
3. Change Shipping to **Fail · 503 error**. Send a new sample and open that event. Orders should deliver while Shipping retries.
4. For automatic recovery, restore Shipping before the fifth attempt. To exercise manual recovery, leave it failing until it appears in **Dead letters**. The four retry delays total 30 seconds, plus processing time.
5. Restore Shipping to **Healthy · 200 OK**. Replay only the matching dead letter. Reopen the original event and verify both deliveries succeeded, Shipping retained its failures and Orders received no extra attempt.

Leave both simulators healthy. The hosted workspace is shared.
