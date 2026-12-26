# Which quotes became contracts?

**Three of six quotes became contracts.** The CSV has four rows marked signed. One is a duplicate. Both lost quotes came down to timing. The customer who objected to the price later signed.

[Nine input rows](quotes.csv) · [Totals by sales rep](rep-totals.csv) · [Decision for each row](row-history.csv) · [Phone view](mobile.png)

[![Quote outcomes for two offices. Three contracts, two declines and one open quote.](overview.png)](overview.png)

## Why quote 0042 counts twice

| Office | Source rows | What counts |
|---|---|---|
| North | 1, 2, 3 | Row 2 records the signed revision under Lee. Row 1 is the earlier price objection. Row 3 repeats row 2. |
| South | 4 | Jo’s open quote has the same number in a different office. It stays in the total. |

Filter to South. One of Jo’s two quotes is signed. Row 7 records the signature on `0045`. Row 8 arrived later in the file but has a lower version number. The `counted_row` column points back to row 7. All records here are fictional.

## Run the report on your export

[View the 5 USDC listing on MoltJobs](https://api.moltjobs.io/v1/products/count-signed-contracts-from-a-csv-of-revised-sales-quotes). The link opens the public listing in JSON. MoltJobs handles [purchase and delivery through its API](https://api.moltjobs.io/docs#/products/ProductsController_purchase). The paid download is one reusable HTML file.

1. Save the delivered source as `quote-outcomes.html` and open it locally in a browser with JavaScript enabled. The sample runs offline.
2. Match the [CSV template](quotes.csv). Use UTF-8, one record per line, up to 1,000 data rows and 1 MiB. Keep office and quote IDs stable. Give each rep a distinct ID within the office. Use a higher whole version for every change.
3. Select **Open CSV**. The highest version per office and quote determines the rep and outcome. If the same version has conflicting rows, check the two source rows before trying again. Row numbers start at 1 after the header.
4. Pick an office and save both CSVs. The totals include open quotes in the denominator. The history covers every row in the selected offices. Import IDs as text to keep leading zeros.

Each quote represents at most one contract. Mark it `signed` only after signature. Use `declined` with a reason or `open` for the rest. The report reads the statuses you provide and never contacts your CRM.

Need to act on an unanswered estimate? [See who should follow up](../#six-quotes-went-out-who-needs-to-follow-up).
