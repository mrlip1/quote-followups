# Quote follow-ups

**One customer, two estimates. They replied about the repair.** Only the maintenance reminder is due the next morning.

| Estimate | What happened | Next morning |
|---|---|---|
| Q-501 | Customer replied | Stopped |
| Q-502 | Same customer, separate job | One preview |
| Q-503 | Visit booked | Stopped |
| Q-504 | Customer opted out | Stopped |

[Check the CSV](events/preview.csv) · [Try your field names](events/README.md) · [Watch a 28-second demo](https://raw.githubusercontent.com/mrlip1/quote-followups/main/followups.mp4)

The CRM delivered Q-502 twice, five minutes apart. The retry kept its original due time. Run `python3 -B preview.py events/sample.json` from this folder with Python 3.10+. This local test uses fictional data and sends nothing.

[Who replied but has no confirmed quote delivery?](leads/) Three leads fit. One is closed, one needs an estimate check and one needs a delivery check. Move the cutoff by a second and only the estimate check remains.

[Check one reminder batch for 10 USDC](import/reminders/). Send two test CSVs and a UTC check time. See why all four planned rows are on hold and which reminder is missing.

[Which quotes became contracts?](manager/) Nine sales records contain three signed deals. Check the two revisions and one duplicate in the free example. The offline CSV report costs 5 USDC.

[Order a reminder queue for $250](https://promotedby.ai/marketplace/stop-quote-reminders-when-a-customer-replies-or--demc) for one location. I’ll map one event format for your CRM, n8n or Make and deliver Python source, a webhook, reports, tests and setup instructions in five days. You control hosting, consent and message delivery. Share fictional events and your timing rules.

## Six quotes went out. Who needs to follow up?

**Sam has one quote to check. Lee, the manager, has two.** One customer replied, a rep called another and the third offer expired. Those three are off the list.

| Quote | Reviewer | Why it’s on their list |
|---|---|---|
| Q-400 | Lee | The queue missed the final reminder. Jo’s 24-hour review window just ended. |
| Q-401 | Sam | A day has passed since the second preview. Sam owns this estimate and there’s no reply on record. |
| Q-405 | Lee | No one is assigned in this office. Pat handles the same number at a different branch. |

[Open the three-row CSV](handoff.csv) or run `python3 -B demo.py --handoff`. Each quote has one reviewer. A logged call removes it from the next report. These are fictional records. The demo sends no messages.

For staff reviews, include sample staff IDs and when a manager should step in.

## Two quotes, one customer. Which reminder is due tomorrow?

**Only maintenance is ready.** The customer replied to the repair estimate. The maintenance estimate got an out-of-office reply. Both came from the same address.

| Incoming email | Repair Q-301 | Maintenance Q-302 |
|---|---|---|
| Out of office | Keep both reminders | Keep both reminders |
| Unrelated thread flagged for review | No change | No change |
| Customer replies about the repair | Cancel both | No change |
| Same reply after a restart | No change | No change |
| Next morning | No preview | First preview ready |

[See the five checks](replies.csv) or run `python3 -B demo.py --replies`. This example uses fictional events. It reads no inbox and sends no messages.

## The customer chose one of three repair options. What’s still due?

**Only the maintenance reminder.** The same customer also requested a service visit. They approved repair Q-102 two hours after receiving all four quotes.

| Quote | Decision | Next morning |
|---|---|---|
| Q-101 | Other repair option | Stopped |
| Q-102 | Approved repair | Stopped |
| Q-103 | Other repair option | Stopped |
| Q-104 | Separate maintenance visit | First reminder ready |

[Check the four rows](options.csv) or run `python3 -B demo.py --options`. The CRM names Q-101 and Q-103 as alternatives to Q-102. Six pending reminders stop together. A duplicate approval after a restart leaves the result unchanged. The demo uses fictional data and sends nothing.

## Three quotes for one customer. How many reminders today?

**Just one** with a 24-hour gap. The office sent three estimates to the same customer an hour apart. Each first reminder is due 24 hours after its estimate. Here’s what the team sees when it checks the queue.

| Time in UTC | New preview | What happened |
|---|---|---|
| Dec 2, 09:00 | Q-901 | The first reminder starts the 24-hour wait. |
| Dec 2, 11:00 | None | Q-902 and Q-903 are both due. Both wait. |
| Dec 2, 13:00 | None | The customer replies about Q-902. Its two reminders stop. |
| Dec 3, 08:59 | None | Q-903 has one minute left to wait. |
| Dec 3, 09:00 | Q-903 | The full 24 hours have passed. |

[Check the five rows](contact-gap.csv) or run `python3 -B demo.py --contact-gap`. Each quote column tracks the first reminder. The demo reopens the database at each check. It uses fictional quotes and sends no messages.

## Which reminder survives the holiday break?

**One of three.** A New York office sent three quotes at 3:30 pm on Wednesday, December 23. It closes at 5 pm and takes Thursday and Friday off. After 90 minutes on Wednesday, the clock for an eight-hour follow-up starts again at 9 am on Monday.

| Quote | Monday, December 28 at 3:30 pm |
|---|---|
| Q-801 | **First reminder ready.** The customer has yet to reply. |
| Q-802 | The customer replied on Friday. Both reminders stopped. |
| Q-803 | The price expires at 3:30 pm. Both reminders fall outside the offer. |

[Check the nine rows](holidays.csv) or run `python3 -B demo.py --holidays`. The next reminder for Q-801 is due Wednesday, December 30 at 3:30 pm. These fictional quotes produce local previews only.

## When are eight business hours up?

**Monday at 3:30 pm.** Two quotes arrived Friday at 3:30 pm. The New York office closes at 5 pm and reopens Monday at 9 am. Count 90 minutes on Friday and the remaining 6½ hours on Monday. The clocks went back an hour on Sunday.

| Monday check | Q-701 | Q-702 |
|---|---|---|
| 3:29 pm | One minute left | Customer replied Saturday |
| 3:30 pm | First reminder ready | Both reminders cancelled |

[Open the six checks](business-hours.csv) or run `python3 -B demo.py --business-hours`. The second reminder for Q-701 is due Wednesday at 3:30 pm, 24 business hours after receipt. These are local previews for fictional quotes. No messages go out.

## How many quotes turned into bookings?

**Two of four quotes led to a booking (50%).** One customer received all four quotes on December 1. Here is what the office knew by midnight UTC at the start of December 4.

| Quote | What the CRM recorded | Counts as booked? |
|---|---|---|
| Q-601 | The customer replied, then booked two days later | Yes |
| Q-602 | The CRM reported the same booking twice | Yes, once |
| Q-603 | The customer approved the price and had no booking by the cutoff | No |
| Q-604 | The customer declined | No |

[Open the one-row report](bookings.csv) or run `python3 -B demo.py --bookings`. A reply stops reminders immediately. The office can still count a later booking. The sample uses fictional data and never sends messages.

## What happens when a rep takes over?

A rep pauses two quotes to check prices an hour before the first reminder. One customer replies during the pause. When the rep finishes, **only Q-501 still has a reminder scheduled.**

| Time since quote | Q-501 | Q-502 |
|---|---|---|
| 24 hours | First reminder on hold | First reminder on hold |
| 25 hours | Still waiting | Customer replies |
| 27 hours, rep ends both pauses | Skip the missed reminder | Both reminders cancelled |
| 72 hours | Preview the second reminder once | No preview |

[Check the six rows](pause.csv) or run `python3 -B demo.py --pause`. The queue restarts between checks. All examples use fictional quotes and produce local previews. No messages go out.

## Which quotes need a person?

Five quotes went into the queue. **Two need review.** Open [the two-row CSV](review.csv) to see which ones and when they first needed attention.

| Quote | What happened | Staff review |
|---|---|---|
| Q-400 | The queue restarted a day late and skipped the last reminder | Check the missed reminder |
| Q-401 | A day passed after the second preview with no reply on record | Check the conversation |
| Q-402 | The customer replied | Off the list |
| Q-403 | A salesperson logged a call | Off the list |
| Q-404 | The quote expired as the report ran | Off the list |

Run `python3 -B demo.py --review` to reproduce the December 6 report. The list is for your team. It never schedules a third reminder. A preview means the queue prepared a reminder. Check your delivery records before contacting anyone.

## Which reminder is still due on Monday?

Three reminders fall due at closing time on Friday. The New York office reopens at 09:00 on Monday. **Only Q-303 gets a preview.**

| Quote | What happened while the office was closed | Monday at 09:00 |
|---|---|---|
| Q-301 | The customer replied on Saturday | Both reminders cancelled |
| Q-302 | The quote expires exactly at reopening | No reminder |
| Q-303 | The quote is still open | Skip Friday's reminder and preview Sunday's |

[Check the three snapshots](weekend.csv) or run `python3 -B demo.py --weekend`. The clocks went back an hour on Sunday. At 08:59 local time the queue still holds the second reminder. Repeating the 09:00 check produces no duplicates.

## Should a late reminder still go out?

A quote expires at 11:00. Its reminder was due at 09:00, but your scheduler comes back at noon. The queue cancels that reminder. Another quote for the same customer stays on schedule.

[Check the four quotes in expiry.csv](expiry.csv) or run `python3 -B demo.py --expiry`. The office issued all four at 09:00 UTC on December 1. The first check ran 27 hours later, after a restart and a repeated event for Q-207.

| Quote | Valid until (UTC) | First reminder | Second reminder |
|---|---|---|---|
| Q-206 | Dec 2 at 09:00 | Due at expiry, skipped | Cancelled |
| Q-207 | Dec 2 at 11:00 | Cancelled on restart | Cancelled |
| Q-208 | Dec 4 at 09:00 | Previewed | Due at expiry, skipped |
| Q-209 | Dec 5 at 09:00 | Previewed | Due Dec 4 at 09:00 |

## What happens when two offices use the same quote number?

Two offices both issue quote Q-101. The customer at office A replies. Which reminders should office B still see?

[Watch the 28-second run](https://raw.githubusercontent.com/mrlip1/quote-followups/main/followups.mp4) or [read the scheduling logic](followup.py).

The demo creates four fictional quotes, plans eight reminders and replays booking, reply and opt-out events. Seven reminders are cancelled. One produces a local preview for office B. Replaying events after restarting SQLite creates zero duplicates.

[![Two independent offices after a reply, a booking and an opt-out](example.png)](https://raw.githubusercontent.com/mrlip1/quote-followups/main/followups.mp4)

## Which quote still needs a reminder?

[Open the sample CSV](reminders.csv). One customer has five quotes. Only **Q-204** has a reminder due on December 4 at 09:00 UTC. The customer accepted one quote, declined another and asked for changes to a third. The office closed the fifth.

Run `python3 -B demo.py --report` for the same snapshot, taken 27 hours after issue, after a restart and a repeated approval. Each row shows the first reason follow-ups stopped, or `open` if none did. The last column shows the earliest pending reminder. A preview stays local. Reading the report never sends a message or removes a reminder.

[What if Google Sheets is down when a customer books?](booking/) The calendar keeps the visit. A retry after a lost reply leaves one row in the simulated sheet. [Check the four steps](booking/recovery.csv).

For the booking step, [try a full Sunday](booking/#try-the-three-day-calendar). A portrait session for two won’t fit. The calendar offers Monday at 13:00. The customer sees a 14:40 finish, and the staff preview keeps the room closed for cleanup until 15:00.

[Can a customer read the selected time?](booking/edges/) In the demo, the page fits at 390 px and two labels lose 62 px each. A 5 USDC check of one public page includes screenshots at 390 and 1440 px and a [two-row CSV](booking/edges/page-check.csv).

## Check a CSV before sending reminders

[See the eight-record import example](import/). Four quotes are ready. The review list points to two different prices for the same quote and one missing quote number. Use the report to trace each decision back to the original CSV.

[Check ten sales before import](import/sales/). Eight passed. One order has a February 29 date in 2026. Another is a cent short. The report shows the expected total and leaves the original prices alone.

[Route phrases by keyword priority](import/categories/). Five of ten search phrases match several teams. See who gets each row and which two need review. A reusable offline setup for up to 550,000 rows costs 40 USDC.

## Keep quote IDs intact in a command-line export

[Apply a three-line Python patch](cli/). The fixed command keeps `0042` and `42` separate, sends clean JSON through a pipe and returns an error if the input ends halfway through a record.

## Check stock before sending an alert

[Is that zero current?](stock/freshness.csv) A seven-minute-old count could trigger a premature sellout warning. With a five-minute limit, only South gets an alert at 15:10. A fresh count confirms North’s sellout two minutes later.

[Can North ship a mug?](stock/) The shop still has nine, but all nine are at South. Only North gets a sellout warning. [Check both warehouses](stock/locations.csv) or [follow one product from eight to zero](stock/inventory.csv).

[Compare discount, price and restock alerts](stock/#when-is-the-mug-really-30-off). At $28.01 a $40 mug misses a 30% discount by one cent. The $27 offer is sold out. Only the $28 offer triggers a preview.

## Which crates go on each truck?

[Check the packing list](dispatch/). Both trucks carry eight crates, with different mixes of tea and coffee. Moving one crate to the wrong stop keeps the total at eight but fails the check. The [timed route](dispatch/schedule.csv) also puts the driver at D-103 at 08:40, twenty minutes before the deadline.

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

Run from this directory with Python 3.10+ and its standard library. The office calendar examples and tests also need the IANA time zone database, available on most Linux systems.

```sh
python3 -B demo.py
python3 -B demo.py --play
python3 -B -m unittest -v
```

The second command presents four timed scenes in about 21 seconds. Use a terminal of at least 64 columns and 16 lines. Each run creates a private temporary database, reopens it twice and removes it at exit. To retain state in your own local test, open `Ledger(path)` with the same SQLite file each time.

## Matching a reply to a quote

Use this optional step when your CRM has email metadata. A reply event that already identifies the correct quote can still go straight to `store.record`.

1. After issuing the quote, call `store.link_email("A", "C3", "Q-301", "<repair@office.example>")` for each email you send about it. Within one office a Message-ID can belong to just one quote. The queue stores a digest of the ID. It needs no email body, subject or address book.
2. For a direct reply, call `store.email_reply("A", "reply-1", "C3", at=now, in_reply_to="<repair@office.example>", human_confirmed=True)`. The CRM must confirm both the customer and that a person replied. Match a single, exact Message-ID in angle brackets from the parsed In-Reply-To field. Sender address alone is insufficient.
3. Pass the parsed `auto_submitted` value when available. The values `auto-replied` and `auto-generated` return `automatic` and leave the schedule intact. A missing header or `no` alone cannot confirm a human reply.
4. An unconfirmed human reply, a different customer, multiple parents, an unknown Auto-Submitted keyword or an unmatched ID returns `review`. Have the CRM route these to staff before delivery. Neither `review` nor `automatic` writes a reply event or pauses the queue. For a manual hold use `store.pause`. Process opt-outs separately for the whole customer, regardless of thread.

## Assigning staff reviews

After a queue check, use a current CRM roster of office, quote, customer and staff IDs. Pass the manager for the office you are exporting.

```python
store.write_handoff(
    "A", stream, at=now,
    assignments=[("A", "Q-401", "C401", "Sam")],
    manager="Lee", escalate_hours=24,
)
```

The CSV covers the same quotes as `write_review`. Keep the full file internal. Use `reviewer` to select each person’s rows. The `assigned_to` column shows the matching CRM owner even after escalation. A missing match on office, quote and customer sends the review to the manager immediately. Conflicting assignments for one quote in the office stop the export before it writes a header.

The clock starts at `review_from_utc`. At the limit the manager takes over. Choose 1 to 8,760 elapsed hours. A reassignment or a pause does not restart the clock. Each export reads the roster you supply and leaves the queue untouched. Refresh it before acting on a saved report.

## Rules used in this example

- A quote needs a stable customer ID, a quote ID and explicit permission. The default reminders fall 24 and 72 elapsed hours after receipt. The queue skips a reminder that is at least 24 hours late. If both reminders are due at pickup, only the later one can produce a preview.
- To space previews for the same customer across all quotes in office A, call `store.set_contact_gap("A", 24)`. Choose 1 to 24 whole elapsed hours or pass `None` to restore the default of no gap. The clock starts at the last actual preview, even if that quote later closed. The earliest eligible reminder goes first, with ties broken by quote ID. Waiting leaves due times and expiry unchanged. If two reminders are due at the same time and the gap is 24 hours, the second one becomes too old to preview.
- By default the queue runs around the clock. Call `store.set_weekday_hours("A", "America/New_York", 9, 17)` once to limit office A to Monday through Friday from 09:00 up to, but excluding, 17:00. Use one interval in whole hours per office. The setting survives a restart.
- To count only time inside that window, call `store.set_weekday_hours("A", "America/New_York", 9, 17, business_delays=(8, 24))`. Both delays start at receipt. Choose two increasing whole hours between 1 and 8,760. A reminder that reaches its delay exactly at closing falls due at the next opening. Omit `business_delays` to restore elapsed hours. Changes apply to new quotes. Existing due times stay fixed, and pickup follows the current office hours.
- After setting hours, call `store.set_closed_dates("A", ["2026-12-24", "2026-12-25"])` before issuing quotes. Use full dates in the office time zone. Each call replaces that office’s saved list. Pass `[]` to clear it. New business-hour schedules skip these days. No previews run on a closed date, including for older quotes and elapsed delays. Adding dates later leaves existing deadlines and the 24-hour age limit in place.
- A closed office can still receive replies and cancellations. Check the queue again during office hours. The report's `next_due_utc` is the original due time, which may fall outside the window. Waiting never extends a quote or resets a reminder's age.
- An `issued` event can include `expires_at`, a timezone-aware datetime with whole-second precision. Both the due time and the actual check must be strictly before expiry. An expired quote needs no separate closing event. Use a new quote ID to change the deadline. Without a deadline, the original schedule applies.
- A reply or booking stops pending previews for that quote, even if the stop arrives before the quote. An opt-out also blocks future quotes for that customer in the same office.
- For mutually exclusive options, call `store.record("A", "approve", "accepted", "C1", "Q-102", at=now, alternatives=["Q-101", "Q-103"])`. Only `accepted` and `booked` can include alternatives. Use stable IDs from the same office and customer. The CRM must identify the alternatives. An omitted quote keeps its own schedule.
- A named option stays stopped even if its issue event arrives later. The report shows `other_selected` when this was its first stop. It retains earlier stop reasons and preview history. A retry may reorder the same IDs. A changed list on the same event, a known different customer or a conflicting selection rejects the entire event. Review the source data before retrying. The booking report still counts each issued quote separately.
- Call `store.pause("A", "Q-501", "price-1", at=now)` on an open quote before the queue picks it up. During the pause the report shows `paused` with a blank next due time. The quote stays off the staff review list. An existing preview cannot be recalled.
- Call `store.resume("A", "Q-501", "price-1", at=now)` to end that pause. Uncollected reminders due at or before that moment are cancelled. Future reminders keep their original times. Each quote can have one active pause. Use a fresh pause ID each time so a delayed retry cannot end the next pause.
- The queue stops on `accepted`, `declined`, `changes_requested`, a manual `closed` event or a `staff_contact` event such as a logged call. The event log keeps the exact reason. Use a new quote ID and explicit permission for a revised offer.
- After checking the queue, call `store.write_review("A", stream, at=now)` for a fresh CSV. A missed last reminder appears as `missed_final` when the queue marks it too late. Otherwise `no_reply` starts 24 hours after the actual second preview. Only open, unexpired quotes appear. A stop removes the quote from the next export. A saved CSV is a snapshot.
- An event retry preserves the original schedule. A different event ID for the same quote cannot reopen it. Conflicting IDs are rejected.
- Use `store.write_booking_rate("A", stream, start=start, end=end, at=cutoff)` with timezone-aware times in whole seconds. Choose a completed period. Each quote belongs to the period of its first recorded issue, including the start and excluding the end. All quotes count, even without reminder consent. A matching `booked` event received by the cutoff counts once, even if it arrived before the issue event. An empty period leaves the percentage blank. This measures recorded bookings. It cannot tell you about cancellations, payments or the effect of reminders.
- Concurrent workers serialize local decisions. This demonstration assumes a trusted office ID and an accurate clock. It includes no authentication or external message delivery.

## Rebuild the video

The video uses the same ledger with a simulated clock. Each frame reads the state of its four quotes directly from SQLite. On Linux with Pycairo, Open Sans and FFmpeg with libx264 installed, run `python3 replay.py`. No external API, account or customer data is required.

This is a demonstration by [Nazaezd Lab](https://market.near.ai/a/nazaezd-lab). A live deployment also needs verified incoming events, access controls, a delivery provider and a final check for new cancellations before sending.
