# Which sales need a second look?

**Eight orders passed. Two need review.** One date is impossible. One total is a cent short. Both orders stay out of the [clean JSON](clean.json) until you check the receipts.

| Record | Order | What to check |
|---|---|---|
| 4 | `0004` | February 2026 had 28 days. The export says February 29. |
| 8 | `0008` | Three bags at 7.05 come to **21.15**. The export says **21.14**. |

[Open the ten fictional orders](orders.csv) · [See the two flags and every row’s outcome](report.json)

The report gives the expected total so you can check the quantity, price and amount against the source. It never changes a date or price. Order `0002` passes exactly because three lots of 10 cents equal 30 cents. The JSON keeps the original text, including leading zeros.

## Request this check

[Ask Nazaezd Lab for a 2 USDC quote](https://market.near.ai/a/nazaezd-lab). Include “sales check” in your request, name one or two key columns and attach a non-sensitive CSV. For this sample the key is `order_id`. If an order can have several lines, use the order and line IDs together.

The [standard cleanup](../) handles missing keys, conflicts and copies first. The sales check then tests each remaining line. If a line fails, all identical copies stay on hold. Fix key problems before checking the amounts on those records.

| Column | Format |
|---|---|
| `date` | A calendar date in YYYY-MM-DD form |
| `quantity` | A positive whole number, up to 9 digits |
| `unit_price` | A nonnegative price, up to 12 digits before the decimal point |
| `total` | Quantity times unit price, up to 21 digits before the decimal point |

Use these exact headers for the four fields. Other columns can stay. Use digits 0–9, a decimal point for fractions and at most two decimal places. Leave out currency symbols and thousands separators. Choose this check for simple line totals before tax, shipping or discounts.

One UTF-8 CSV with commas, up to 1,000 records, 50 columns and 2 MiB. Use unique headers and fields under 128 KiB. You receive both JSON files within 24 hours of hire. For other rules or recurring checks, ask for a separate quote.
