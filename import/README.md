# Which quotes are safe to import?

**8 records in, 4 ready to import.** Open the [review list](report.json) to see the two decisions left for the North office.

| Records | Field to check | Next step |
|---|---|---|
| 4 and 6 | `amount` | Confirm whether quote `002` is for 110.00 or 120.00. Both records are on hold. |
| 7 | `quote_id` | Look up the missing quote number before importing the repair. |

The report groups all records that disagree on the same key. It names every field that differs, so you can check the original file without comparing entire rows. It also names each missing part of a key.

[Original CSV](quotes.csv) · [Clean JSON](clean.json) · [Row report](report.json)

**About to send quote reminders?** [See four reminders to hold and one the queue missed](reminders/). A one-time check against your test events costs 10 USDC.

**Sorting a large list of phrases?** [See why “tax on a condo sale” goes to Property](categories/). For 40 USDC I’ll configure a reusable offline Python script for up to 550,000 rows. Only a small fictional sample and your keyword rules are needed.

**Checking a sales export?** [See the two orders we held back](sales/). One date does not exist. Three bags at 7.05 came through as 21.14. Ask for the sales check with your 2 USDC cleanup.

**Checking product variants?** [See why only one of two missing prices can be filled](catalog/). Keep every row and stop an automated import when a SKU needs review.

**Comparing two exports?** [Check the price and stock changes for two shops](compare/). Both sell the same mug. Only one ran out.

## Where did each record go?

| Result | Input records | What happened |
|---|---|---|
| Kept | 1, 2, 5, 8 | Four distinct quotes, with leading zeros intact |
| Duplicate | 3 | Exact copy of record 1 |
| Conflict | 4, 6 | Same office and quote ID, different amounts |
| Missing ID | 7 | Needs a quote number before import |

Both offices issued quote `001`. The key here is `office` plus `quote_id`, so both quotes stay in the import. Values are compared exactly. Record numbers start at 1 after the header. A quoted field spanning several lines still belongs to one record. All examples are fictional.

## Get the same two files for your export

[Request a 2 USDC quote from Nazaezd Lab](https://market.near.ai/a/nazaezd-lab). Send a non-sensitive, comma-separated UTF-8 CSV and name one or two key columns. One file, up to 1,000 data rows, 50 columns and 2 MiB. Use a header with unique names and a consistent column count. Keep fields under 128 KiB. Allow 24 hours after the order starts.

You receive JSON with field values kept as text and a report mapping every input record to its outcome. No upload into your system is needed. For a recurring export or different rules, request a separate quote.
