# Submission checklist

## Complete

- [x] FastAPI service with durable PostgreSQL ingestion
- [x] Transactional outbox and RabbitMQ publisher
- [x] Delivery workers with manual acknowledgement
- [x] Retry, replay, dead-letter, and lease recovery flows
- [x] Destination simulator with success, failure, and slow modes
- [x] Operations dashboard with charts, filters, event detail, and dead-letter views
- [x] `PRODUCT.md`
- [x] `ARCHITECTURE.md`
- [x] `LLD.md`
- [x] `README.md`
- [x] Docker Compose and production-shaped service containers
- [x] Acceptance smoke test
- [x] Stress verification at 200 events
- [x] Real commit history pushed to GitHub

## Before final submission

- [ ] Choose a production host and configure managed PostgreSQL and RabbitMQ
- [ ] Set production API secrets and disable private destination URLs
- [ ] Check background worker and scheduler limits on the selected host
- [ ] Verify the deployed URL in a private browser window
- [ ] Export the raw Codex sessions into `/ai/sessions`
- [ ] Decide whether to run Paxel and add `/ai/paxel-report.pdf` or document the opt-out in `PROMPTS.md`
- [ ] Record the five-minute demo using `DEMO.md`
- [ ] Add final hours spent and deployed links to the submission response

## Known local limitations

- The local workspace contains stress-test history in PostgreSQL. A production deployment should start with a clean database or a deliberate demo seed.
- Docker image builds require a working Docker BuildKit installation. The application and Compose configuration validate locally.
