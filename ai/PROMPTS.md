# AI work notes

## Prompt that shaped the architecture

The most important direction was to pause implementation and agree on a fault-tolerant HLD first. That led to PostgreSQL as the source of truth, a transactional outbox, RabbitMQ for delivery dispatch, independent destination queues, and at-least-once delivery with stable idempotency keys.

## A time the AI was wrong

The first implementation started with a Node and SQLite prototype before the architecture discussion was complete. That was corrected by pausing implementation, comparing queue options, and moving the primary backend to FastAPI, PostgreSQL, RabbitMQ, SQLAlchemy, and Alembic.

## A failed prompt and rewrite

The early request to review the assignment was interpreted as permission to build immediately. The rewritten direction explicitly required architecture review, tradeoffs, invariants, acceptance tests, and deployment constraints before implementation.

## Decision against an AI suggestion

RabbitMQ was selected over Kafka for this assignment. Kafka is a strong future option for very high-volume event streaming, while RabbitMQ maps more directly to durable webhook jobs, acknowledgements, routing, and backpressure within the take-home scope.

## Tools and models

- Codex for architecture, implementation, tests, documentation, and browser verification
- Excalidraw for the HLD
- FastAPI, SQLAlchemy, Alembic, asyncpg, aio-pika, PostgreSQL, RabbitMQ, and Docker

## Rules and setup used

The project followed the approved HLD and LLD, with system invariants, transactional outbox rules, explicit retry classification, lease recovery, dead-letter routing, and acceptance smoke tests.

## Paxel note

Paxel was not run during this session. The raw AI session exports should be copied into `/ai/sessions` before submission if the required privacy review and upload decision are approved.
