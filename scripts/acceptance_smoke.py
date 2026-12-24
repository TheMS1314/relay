"""Run the core Relay acceptance scenarios against a running API and workers."""

import asyncio
import os
import time

import httpx


BASE_URL = os.getenv("RELAY_URL", "http://127.0.0.1:8100")
TOKEN = os.getenv("RELAY_TOKEN", "dev-token")
HEADERS = {"Authorization": f"Bearer {TOKEN}", "content-type": "application/json"}


async def main() -> None:
    async with httpx.AsyncClient(base_url=BASE_URL, headers=HEADERS, timeout=15) as client:
        destination = (await client.post("/v1/destinations", json={"name": "Acceptance simulator", "endpoint_url": "http://127.0.0.1:8100/simulate/placeholder", "concurrency_limit": 10})).json()
        destination_id = destination["id"]
        await client.patch(f"/v1/destinations/{destination_id}", json={"endpoint_url": f"http://127.0.0.1:8100/simulate/{destination_id}"})
        await client.post(f"/v1/simulator/{destination_id}/mode", json={"mode": "success"})

        responses = await asyncio.gather(*[
            client.post("/v1/events", json={"source_id": "acceptance", "provider_event_id": f"load-{index}", "event_type": "order.paid", "payload": {"index": index}})
            for index in range(100)
        ])
        assert all(response.status_code == 202 for response in responses), "every event must be accepted"
        print("accepted 100 events")

        failing = await client.post("/v1/simulator/{}/mode".format(destination_id), json={"mode": "fail"})
        assert failing.status_code == 200
        outage = (await client.post("/v1/events", json={"source_id": "acceptance", "provider_event_id": "outage", "event_type": "order.paid", "payload": {"case": "recovery"}})).json()["event_id"]
        await asyncio.sleep(35)
        failed_detail = (await client.get(f"/v1/events/{outage}")).json()
        assert any(delivery["status"] == "failed" for delivery in failed_detail["deliveries"]), "outage must reach failed state"

        await client.post(f"/v1/simulator/{destination_id}/mode", json={"mode": "success"})
        await client.post(f"/v1/events/{outage}/replay")
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            detail = (await client.get(f"/v1/events/{outage}")).json()
            if any(delivery["status"] == "delivered" for delivery in detail["deliveries"]):
                print("replay delivered the recovered event")
                return
            await asyncio.sleep(1)
        raise AssertionError("replayed event did not deliver before timeout")


if __name__ == "__main__":
    asyncio.run(main())
