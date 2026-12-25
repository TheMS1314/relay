# AI work notes

[Read the conversation](sessions/conversation.md) · [Browse the session exports](sessions/README.md)

## Direction that shaped the architecture

> firstly instead of starting we will discuss architecture and its TRADEOFFS and all before starting whencwe agrree with our system high level design which can be fault tolerant as well scalable then it will be easy to implement and all as well will discuss our tech stacks as well.

The user paused implementation until the guarantees and tradeoffs were explicit. That led to FastAPI, PostgreSQL as the event record, a transactional outbox, and independent RabbitMQ delivery queues.

## A wrong result and how it was found

> in where this stand 200% delivered make it look more formatted

Dashboard feedback exposed an impossible delivery percentage. The counts were originally queried independently and could disagree during updates. The revision reads all delivery counts in one aggregate query, shows the numerator and denominator, and verifies that the rate stays within its physical bounds.

## A failed prompt and rewrite

> review it, its my task and go through each and every instructions thoroughly.

The assistant treated review as permission to start a Node and SQLite scaffold. The rewritten request in the first section called for an architecture discussion before implementation. The early scaffold was superseded by the agreed FastAPI and PostgreSQL stack.

## A decision against the assistant's interpretation

> diffenrt kinds of graphs not only menas bar, line and all even though that decision was good but from x and y parameters or variables means diff kinds of plots btw diff quantities which provide diff insights

The assistant initially changed the appearance of a single metric. The user kept the chart styles and asked for measures and dimensions that answer operational questions. The chart can now compare traffic and outcomes by time, event type, or destination.

## Rules, tools, and models

> now work on other stuff we will make it more finished afterwards now firstly make it complete product so follow our that principal: **Design → Validate → Implement → Test → Iterate. and make this whole complete and then will discuss about host and all so complete all oteht things otehr than that.**

I used this rule to prioritize reliability tests before hosting. The two short Codex sessions helped review the dashboard changes. For the walkthrough, the ElevenLabs text-to-speech skill provided Indian English narration (Shardul K, Deep Dive Documentary), and Python and FFmpeg combined the recording, motion graphics and captions.

Codex session metadata lists GPT‑6.2 Sol and GPT‑6.3 Astra. Excalidraw was used to discuss the architecture. GitHub records the implementation history, and Railway hosts the API and worker with PostgreSQL and RabbitMQ. Pytest and isolated Chrome runs cover reliability and dashboard behavior.

## Paxel reflection

[View the report on Paxel](https://paxel.ycombinator.com/results/qcbzut8a)

The [Relay project report](paxel-report.pdf) covers four redacted sessions. The PDF preserves the report’s wording and reformats the cards for print. The results page shows the archetype, decision patterns, growth areas and habit statistics. It omits the five individual dimension scores, model mix and planning share.

I disagree with the finding that later dashboard revisions lack visible verification. The dashboard changes are in [the insights commit](https://github.com/TheMS1314/relay/commit/ea2ccc6), and [TESTING.md](../TESTING.md) records Chrome checks for chart controls, health refresh and event details at laptop and phone widths. Paxel’s suggestion still makes sense for my next project. I’ll record the specific check and its result alongside each UI change so it’s easy to find in the session.
