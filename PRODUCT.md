# Product

Riya needs to know which customers were affected after an outage and recover those deliveries without repeating work at healthy receivers. The dashboard puts exceptions first. From a failed delivery, she can inspect the original event, its receiving applications, and each HTTP result before choosing to replay it.

Stripe retries webhook delivery and documents how to list and process undelivered events manually. Hookdeck centralizes retries and recovery across destinations. Relay makes the current delivery outcome and replay action available together, since replaying a provider event blindly can repeat work at applications that already processed it. [Stripe undelivered-events guide](https://docs.stripe.com/webhooks/process-undelivered-events) · [Hookdeck retry documentation](https://hookdeck.com/docs/retries)

The extra feature is the **Event and delivery insights** panel. Riya can compare delivery success or failures over time, by event type, or by destination. A low success rate also shows its denominator, so one failed delivery reads differently from a receiver failing under real volume. This was chosen after the first volume chart was hard to interpret. Billing, teams, a marketing site, provider-specific signatures, and strict ordering are outside this version.

The console uses warm neutral surfaces, editorial headings, and color reserved for status. The first dashboard gave a generic overview. Later versions put failed deliveries first, added named destinations in the attempt timeline, used real chart data, and made loading and completion visible. The layout supports phone-width screens, keyboard focus, and touch.

Next I would add signed provider adapters and a destination-specific service objective. I would measure time from opening the dashboard to identifying the affected receiver, time to restore delivery, and the percentage of accepted events accounted for by destination.
