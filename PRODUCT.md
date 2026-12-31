# Relay for Riya

A customer paid. Orders has the payment, but Shipping missed it during an outage. Riya needs to answer **“Which orders still need to ship?”** and recover those updates without asking engineering to inspect logs or sending successful updates again.

## Start with the affected delivery

A single status for this payment would mislead Riya either way. Calling it successful hides the missing shipment. Calling it failed makes the healthy receiver look broken. Relay keeps one event with a result for each receiving app.

| Riya’s question | Where she finds the answer |
| --- | --- |
| Does anything need my attention? | **Overview** separates accepted events from deliveries and flags failures that need intervention. |
| Which app missed the update? | **Events** puts the payload, destination, HTTP result, response excerpt and attempt history together. |
| What can I safely retry? | **Dead letters** lists deliveries that stopped retrying. After fixing the receiver, Riya can replay one or filter the list and replay the visible set. |

**Pause** holds queued deliveries and scheduled retries for one app without using an attempt. Deliveries already claimed by a worker may finish. Other apps continue receiving events. **Resume** releases held work when due. Events received during the pause skip that app and are not backfilled.

## What informed the design

[Stripe](https://docs.stripe.com/webhooks/process-undelivered-events) documents how to list undelivered events and skip ones already processed. [Hookdeck](https://hookdeck.com/docs/retries) offers automatic retries and manual recovery. I put the decision about what to resend at the destination level. Riya can check the result against the original order and see earlier failures after recovery.

## What changed during testing

The first dashboard gave volume and failures similar emphasis. I moved unresolved failures ahead of routine traffic, paired status colors with words and used warm backgrounds and serif headings to separate sections. On a phone, the event detail opens as a focused view. A reported 200% success rate exposed inconsistent counts during refresh. Relay now calculates delivery totals together and shows the denominator.

I added **Event and delivery insights**. Grouping failures by destination tells Riya whether to investigate Shipping or a wider outage. Grouping by event type tests whether only one workflow is affected. A chart style switch alone could not answer either question. I left billing, team management and a marketing site out of the recovery workflow.

## Next experiment

Before a bulk replay, show how many deliveries and distinct orders will be affected, grouped by receiver. Give operators a mixed outage and compare time to recover the last affected order, missed deliveries and accidental resends with and without the preview. Faster recovery only counts if the error counts stay at zero.
