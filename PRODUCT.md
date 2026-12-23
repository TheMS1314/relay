# Product

Riya’s real problem is uncertainty after an outage. She needs to answer three questions quickly: which events were accepted, which destinations received them, and which items still need action. The most important action is recovering failed deliveries without making a second incident.

Products such as Hookdeck, Svix, and Stripe’s event tooling combine webhook inspection, retries, and replay. The useful pattern is a durable event log plus destination-level delivery state. Relay keeps that model deliberately small and makes the event timeline the primary surface. Every accepted event remains inspectable, and a failing destination cannot block a healthy one.

The extra feature is an outage digest. When a destination accumulates failures, Relay groups the affected events and shows the first failure, the next retry, and the count that will recover when the destination returns. This matters to a three-person team because it turns a noisy stream of red attempts into a bounded decision.

I rejected billing, multi-user roles, signature generation, and a marketing site. They do not help Riya recover last night’s events within this exercise. I also rejected a single aggregate delivery status because it hides the destination that needs attention.

The visual direction is a calm operations console. Warm paper, ink, and signal colors give the dashboard a distinct identity without making an incident feel theatrical. The first version looked like a generic dark dashboard, so I changed it to use a readable serif for context, a compact sans for controls, a quiet event timeline, and a detail drawer that keeps the investigation in one place.

Next I would add signed webhook verification and durable background workers on a managed queue. I would measure time to identify an affected event, successful recovery rate after a simulated outage, and whether every accepted event has a terminal delivery record. The product is working when a new user can send an event, fail one destination, bring it back, and recover the event without reading documentation.
