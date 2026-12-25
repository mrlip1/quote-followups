# Two prices missing. Which one can we fill?

**Row 8 gets 19.00. Row 4 stays blank.** Both codes appear in the price list. Only one points to a single product variant.

[![All eight variants were kept. Two share SKU 0042 and one is missing a code.](overview.png)](mobile.png)

[Original catalog](products.csv) · [Approved retail prices](prices.csv) · [Cleaned CSV](clean.csv) · [Change log](changes.csv) · [Full mobile view](mobile.png) · [Offline report](review.html)

[Get the reusable Python script for 5 USDC on MoltJobs](https://api.moltjobs.io/v1/products/check-1-000-product-variants-and-fill-prices-by-exact-sku-of). The link opens the public listing in JSON. The files here are a free example with fictional products. The download contains the script.

## Read the changes

| Product row | What happened |
|---|---|
| 1 and 4 | Trimming row 1 reveals the same SKU, `0042`, on two finishes. Both are flagged. The price of 29.00 stays in the price list. |
| 2 | SKU `42` is a different code. Its existing price stays at 28.00 even though the list says 25.00. |
| 5 | The SKU is blank. Ask the supplier for the code. |
| 6 | One leading space was removed from `S-21`. |
| 7 | The sample item still costs zero. |
| 8 | Only one product and one price row use `S-23`. The log traces 19.00 to row 4 of the price list. |

## Replay locally

Save the purchased source as `sku_review.py` beside the two input files. Use Python 3.10 or later and a new output folder each time. No extra packages or network access are needed.

```sh
python3 -I sku_review.py products.csv audit --id variant --fill-from prices.csv --fail-on-review
```

Expect eight rows, three edits and four flags on three rows. This example deliberately exits with code **3** so an import can stop for review. Open `audit/review.html` locally. The CSV log lists each edit and each flag separately. Row numbers start at 1 after each file’s header. The original order and all variants are preserved.

Leave out `--fill-from prices.csv` to keep *all* blank prices blank. Run that check in another folder. Expect two edits and five flags on four rows. To automate, keep `--fail-on-review` and continue only on exit 0. Empty catalogs also return 3 with this option. Input and file errors return 2. The default mode writes counts to stdout and exits 0 even with flags.

## Check your own export

- Use UTF-8, commas and 2–50 unique headers. Each file can contain up to 1,000 data rows and 2 MiB. Header names can have up to 80 characters and fields up to 8,192.
- The defaults are `--sku sku --price price`. Supply exact column names for other headers. Add `--id variant` to flag blank variant IDs.
- Matching is case-sensitive after trimming ordinary outer spaces from SKUs. Use an approved retail price list with the same SKU and price headers, currency and units. Only blank prices on unique matches are filled. A missing selected ID also prevents a fill. Use 1–12 digits and optionally a decimal point followed by 1–2 digits. Existing amounts stay as supplied.
- Keep reports private. Read CSV values as text with formulas disabled. Check flags, prices and store requirements before importing.

Comparing two snapshots of the same store? [See the separate price and stock comparison](../compare/).
