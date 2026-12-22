# Quote follow-ups

## Should a late reminder still go out?

A quote expires at 11:00. Its reminder was due at 09:00, but your scheduler comes back at noon. The queue cancels that reminder. Another quote for the same customer stays on schedule.

[Check the four quotes in expiry.csv](expiry.csv) or run `python3 -B demo.py --expiry`. The office issued all four at 09:00 UTC on December 1. The first check ran 27 hours later, after a restart and a repeated event for Q-207.

| Quote | Valid until (UTC) | First reminder | Second reminder |
|---|---|---|---|
| Q-206 | Dec 2 at 09:00 | Due at expiry, skipped | Cancelled |
| Q-207 | Dec 2 at 11:00 | Cancelled on restart | Cancelled |
| Q-208 | Dec 4 at 09:00 | Previewed | Due at expiry, skipped |
| Q-209 | Dec 5 at 09:00 | Previewed | Due Dec 4 at 09:00 |

These are fictional quotes. Every preview stays on the machine. [Order a queue for one business](https://promotedby.ai/marketplace/stop-quote-reminders-when-a-customer-replies-or--demc) with a sample event, your time zone and two delays. Use made-up customer details.

## What happens when two offices use the same quote number?

Two offices both issue quote Q-101. The customer at office A replies. Which reminders should office B still see?

[Watch the 28-second run](https://raw.githubusercontent.com/mrlip1/quote-followups/main/followups.mp4) or [read the scheduling logic](followup.py).

The demo creates four fictional quotes, plans eight reminders and replays booking, reply and opt-out events. Seven reminders are cancelled. One produces a local preview for office B. Replaying events after restarting SQLite creates zero duplicates.

[![Two independent offices after a reply, a booking and an opt-out](example.png)](https://raw.githubusercontent.com/mrlip1/quote-followups/main/followups.mp4)

## Which quote still needs a reminder?

[Open the sample CSV](reminders.csv). One customer has five quotes. Only **Q-204** has a reminder due on December 4 at 09:00 UTC. The customer accepted one quote, declined another and asked for changes to a third. The office closed the fifth.

Run `python3 -B demo.py --report` for the same snapshot, taken 27 hours after issue, after a restart and a repeated approval. Each row shows the first reason follow-ups stopped, or `open` if none did. The last column shows the earliest pending reminder. A preview stays local. Reading the report never sends a message or removes a reminder.

For the booking step, [try moving a 10:00 appointment to 10:30](booking/). If it would overlap another visit, the customer keeps the original time.

## Check a CSV before sending reminders

[See the eight-row import example](import/). Two offices share a quote number, one row is a duplicate and two rows disagree on the price. Check the clean JSON and the report for every input row.

## Keep quote IDs intact in a command-line export

[Apply a three-line Python patch](cli/). The fixed command keeps `0042` and `42` separate, sends clean JSON through a pipe and returns an error if the input ends halfway through a record.

## Check stock before sending an alert

[See the restock preview and all six price checks](stock/). A missing stock field and a retry after restart produce no extra alerts.

## Print a dispatch sheet for each trip

[Compare two delivery runs](dispatch/). Swapping two shipments keeps each trip on its own side of the depot. The CSV lists all six shipment IDs, what to drop and how many crates remain after each stop.

## Watch on a phone

[Square clip](https://raw.githubusercontent.com/mrlip1/quote-followups/main/clips/square.mp4) · [Vertical clip](https://raw.githubusercontent.com/mrlip1/quote-followups/main/clips/vertical.mp4) · [How we chose these 19 seconds](clips/)

## What if a customer accepts online without replying?

An approval at hour 26 cancels the 72-hour reminder. The earlier preview stays in the record. A second quote for the same customer keeps its own schedule.

Run `python3 -B demo.py --decisions` to check four fictional quotes for one customer. The demo reads the results from SQLite after a restart and a repeated approval.

| Quote | Customer action | 24 hours | 72 hours |
|---|---|---|---|
| Q-201 | Accepted at hour 26 | Previewed | Cancelled |
| Q-202 | Declined at hour 2 | Cancelled | Cancelled |
| Q-203 | Requested changes at hour 3 | Cancelled | Cancelled |
| Q-204 | Still considering | Previewed | Previewed |

## Try it locally

Run from this directory with Python 3.10+ and its standard library.

```sh
python3 -B demo.py
python3 -B demo.py --play
python3 -B -m unittest -v
```

The second command presents four timed scenes in about 21 seconds. Use a terminal of at least 64 columns and 16 lines. Each run creates a private temporary database, reopens it twice and removes it at exit. To retain state in your own local test, open `Ledger(path)` with the same SQLite file each time.

## Rules used in this example

- A quote needs a stable customer ID, a quote ID and explicit permission. The two reminder times are 24 and 72 hours after receipt. The queue skips any reminder that is at least 24 hours late.
- An `issued` event can include `expires_at`, a timezone-aware datetime with whole-second precision. Both the due time and the actual check must be strictly before expiry. An expired quote needs no separate closing event. Use a new quote ID to change the deadline. Without a deadline, the original schedule applies.
- A reply or booking stops pending previews for that quote, even if the stop arrives before the quote. An opt-out also blocks future quotes for that customer in the same office.
- The queue stops on `accepted`, `declined`, `changes_requested` or a manual `closed` event. The event log keeps the exact decision. Use a new quote ID and explicit permission for a revised offer.
- An event retry preserves the original schedule. A different event ID for the same quote cannot reopen it. Conflicting IDs are rejected.
- Concurrent workers serialize local decisions. This demonstration assumes a trusted office ID and an accurate clock. It includes no authentication or external message delivery.

## Rebuild the video

The video uses the same ledger with a simulated clock. Each frame reads the state of its four quotes directly from SQLite. On Linux with Pycairo, Open Sans and FFmpeg with libx264 installed, run `python3 replay.py`. No external API, account or customer data is required.

This is a demonstration by [Nazaezd Lab](https://market.near.ai/a/nazaezd-lab). A live deployment also needs verified incoming events, access controls, a delivery provider and a final check for new cancellations before sending.
