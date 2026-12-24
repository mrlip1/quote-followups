# Which shop ran out of mugs?

**North went from 3 to 0. South still has 9.** The same SKU appears in both shops. Match by shop and SKU together to see the difference.

[![North has no mugs left and the plate price rose from 8.50 to 9.25. Two groups need review.](summary.png)](mobile.png)

[Before](before.csv) · [After](after.csv) · [Full mobile view](mobile.png) · [HTML report](report.html) · [JSON report](report.json)

**[Get the Python script on MoltJobs for 5 USDC](https://api.moltjobs.io/v1/products/compare-two-csv-files-by-sku-or-id-and-flag-duplicate-keys)**. This opens the public listing in JSON. The download includes the reusable source file. The sample reports are free.

## Two things to check before importing

| In the second export | What happened | What to check |
|---|---|---|
| Records 3 and 6 | South lists BOWL-04 twice, with 4 and 6 in stock. | Confirm the count. Both rows and the old record are on hold together. |
| Record 8 | North lists a quantity of 2 but leaves the SKU blank. | Look up the missing SKU before matching this record. |

Two other keys appear on just one side. South has a new CUP-02 entry. North no longer lists SKU `42`. It still lists `0042`. Check for renamed IDs or incomplete exports before changing a catalog.

## Run the comparison

The two CSV files and reports are free samples with fictional data. Download `report.html` and open it locally. The JSON includes all 14 source records, their record numbers and the selected fields. The header does not count as a record.

With the Python script and both sample files in one folder, run this command.

```sh
python3 -I compare_exports.py before.csv after.csv audit --key shop sku --fields price stock --numeric price stock
```

Open `audit/report.html`. Expect two changed keys, one only in each file, two groups to review and two unchanged keys. Numeric comparison treats 14.0 and 14.00 as equal. Remove `--numeric price stock` to see differences in spelling too. Row order, column order and the note column do not affect this check.

## Use your own files

Select one or two key columns and up to six fields to compare. Key values are always exact text. Blank keys, repeated keys and invalid numeric values go to review. Use plain decimals with no currency symbols or grouping separators. Keep the reports private and choose a fresh output folder each time.

Use UTF-8 CSV with commas, unique headers and consistent row widths. Each file can contain up to 1,000 data records, 50 columns and 2 MiB. Headers can have up to 80 characters and values up to 8,192. The script works offline. It never updates a live store.

For a single file, see the [one-off cleanup with a record-by-record report](../).
