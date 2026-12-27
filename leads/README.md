# Who replied and still needs an estimate checked?

**Check two leads.** Five of seven leads replied. Three have a reply and no recorded quote delivery at noon. One of those three is already closed.

| Lead | Evidence at noon UTC | Next check |
|---|---|---|
| L-101 | Reply, no recorded send | Ask the estimator whether a quote was prepared. |
| L-102 | Reply and two copies of one send | Check the delivery log before resending anything. |
| L-105 | Reply and a closed case | Leave it closed. |

[Seven fictional leads](events.csv) · [One row per lead](review.csv) · [Counts](totals.csv) · [Python source](../lead_check.py)

Move the cutoff one second forward. The delivery confirmation for L-102 appears. Only L-101 still needs a check. This export alone cannot tell you why a record is missing or whether a customer read a quote.

## Run the example

From the repository root, use Python 3.10 or later. The script runs offline with the standard library. It writes CSV to the terminal and never sends reminders.

```sh
python3 -IB lead_check.py leads/events.csv --as-of 2026-12-02T12:00:00Z
python3 -IB lead_check.py leads/events.csv --as-of 2026-12-02T12:00:00Z --summary
python3 -IB lead_check.py leads/events.csv --as-of 2026-12-02T12:00:01Z
```

## Try a different export

Choose a group of leads opened at one location. Include each lead’s history from opening through the cutoff. Use one lead ID per inquiry, even for repeat customers. The report checks only the first confirmed delivery for each inquiry. It cannot check separate revisions.

Use UTF-8 with the header `event,lead,kind,at`. The limit is 10,000 data rows and 1 MiB. Replace names, addresses and contact details with test IDs. Keep ID columns as text when opening a CSV in a spreadsheet.

| Field | What to supply |
|---|---|
| event | A unique event ID. Identical retries count once. Conflicting copies stop the report. |
| lead | A stable inquiry ID. Both IDs start with a letter or digit. Use up to 64 ASCII letters, digits, periods, underscores or hyphens. |
| kind | One `opened` event per lead, then any of the events below. |
| at | Event time in UTC, down to the second. Events at the cutoff count. Later rows still undergo format and ID checks. |

Use `replied` for a human reply, `sent` for a dispatched quote, `delivered` for confirmation of quote delivery and `closed` for a terminal closure. Exclude auto-replies. A delivery receipt can establish delivery even if the export lacks a send event. Use a new lead ID for a reopened case.

## Read the counts

Each measure counts distinct leads. A lead can appear in more than one measure. L-106 replied twice, once before delivery and once after. It counts once in each reply measure. Only a reply strictly later than the first delivery counts as a reply after delivery.

The three rows below `replied_without_delivery` in [totals.csv](totals.csv) add up to that count. Filter [review.csv](review.csv) to `check_estimate` and `check_delivery` for the staff list. The closed cases in `closed_gap` stay out. These checks never authorize customer contact.

[Order the reminder queue for $250](https://promotedby.ai/marketplace/stop-quote-reminders-when-a-customer-replies-or--demc). For one location I’ll map one CRM event format and include this report if your export tracks leads and delivery. Send a fictional event for each step. The queue uses its own [quote IDs and consent rules](../events/).
