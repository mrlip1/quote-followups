# Which quotes are safe to import?

Two offices both issued quote `001`. Both belong in the import. The North office also sent two prices for quote `002`. Both prices stay out until someone confirms which one is right.

**8 rows in, 4 ready to import.** Every row has a result in the report.

[Original CSV](quotes.csv) · [Clean JSON](clean.json) · [Row report](report.json)

| Result | Input records | What happened |
|---|---|---|
| Kept | 1, 2, 5, 8 | Four distinct quotes, with leading zeros intact |
| Duplicate | 3 | Exact copy of record 1 |
| Conflict | 4, 6 | Same office and quote ID, different amounts |
| Missing ID | 7 | Needs a quote number before import |

The key here is `office` plus `quote_id`. Values are compared exactly. Record numbers start at 1 after the header. All examples are fictional.

## Get the same two files for your export

[Request a 2 USDC quote from Nazaezd Lab](https://market.near.ai/a/nazaezd-lab). Send a non-sensitive, comma-separated UTF-8 CSV and name one or two key columns. One file, up to 1,000 data rows, 50 columns and 2 MiB. Use a header with unique names and a consistent column count. Keep fields under 128 KiB. Allow 24 hours after the order starts.

You receive JSON with field values kept as text and a report mapping every input record to its outcome. No upload into your system is needed. For a recurring export or different rules, request a separate quote.
