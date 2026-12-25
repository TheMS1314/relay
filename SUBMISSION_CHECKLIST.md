# Submission checklist

Source: [Take-home: the missing events](https://claude.ai/artifact/8h7M1G2kfbnVE1h3EXoQvF#6daf34a3-1c42). The brief asks for submission within five days of receipt and a live deployment for 14 days.

| Brief requirement | Evidence |
| --- | --- |
| Accepted events survive interruptions | Transactional ingestion, deduplication, and outbox. Verified that an event accepted with workers stopped survived an API restart and delivered when workers started. |
| Short outages recover automatically | The acceptance test forces a 503, restores the simulator, and requires automatic delivery on a later attempt. |
| Terminal failures need attention | Overview incident banner, Dead letters queue, and five-attempt acceptance case. |
| Inspect the event and every delivery attempt | Events explorer, named destinations, per-attempt HTTP results and response excerpts, and original JSON payload. |
| Recover one or many | Individual replay and bulk replay API. The acceptance test checks both and verifies that historical attempts remain after recovery. |
| Independent receiving apps | Two simulators, one healthy and one failing or slow. Acceptance verifies that the healthy receiver completes while the other retries or responds slowly. |
| Self-serve sample, success, failure, slow response | Send sample event and destination simulator controls in the live dashboard. |
| One additional feature and research | Insights panel and alternatives in [PRODUCT.md](PRODUCT.md). |
| Short product and architecture documents | [PRODUCT.md](PRODUCT.md) and [ARCHITECTURE.md](ARCHITECTURE.md). |
| Code, setup, environment variables, known problems | [README.md](README.md), [architecture](ARCHITECTURE.md), and [acceptance script](scripts/acceptance_smoke.py). |
| Real commit history | The working history is on the default branch of the GitHub repository. |
| Laptop and phone usability | Fresh Chrome sessions checked the deployed product at 1440 px and 390 px with keyboard, hover, and touch. |
| AI sessions and notes | [Session exports](ai/sessions/README.md) and [PROMPTS.md](ai/PROMPTS.md). Includes the [Relay project report](ai/paxel-report.pdf). |
| Demo video, no more than five minutes | [4:17 walkthrough](demo/relay-demo.mp4). |
| Hours spent | Approximately 7 hours, as reported by the author. |
| Hosted release and reviewer login | [Live dashboard](https://ms-relay.up.railway.app/). Share the dashboard password in the private evaluator reply. |

Before sending, check that an unauthenticated reviewer can open the repository and download the demo after making the repo public. Confirm Railway credit and keep the API, worker, PostgreSQL, and RabbitMQ available for the required 14 days. No external submission has been sent.
