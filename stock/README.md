# Three mugs left. When will the next alert come?

The shop wants to reorder at **three mugs**. The monitor flags three, stays quiet at two and gives a separate warning at zero. A missing count at 13:15 never becomes a false sellout.

[Check the six readings](inventory.csv) · [Order a Telegram monitor](https://promotedby.ai/marketplace/telegram-alerts-when-a-price-or-stock-level-chan-2dyw)

| UTC | Units left | Alert |
|---|---:|---|
| 13:00 | 8 | Save the first count |
| 13:05 | 3 | **Low stock** |
| 13:10 | 2 | Already warned |
| 13:15 | Unknown | Keep the last count |
| 13:20 | 0 | **Out of stock** |
| 13:25 | 0 | Already warned |

The two previews use a fictional shop and stay on your machine.

```text
Low stock · Blue mug, 12 oz
MUG-12 · 3 left · Reorder at 3 · 2026-12-01 13:05 UTC
https://shop.example/products/mug-12

Out of stock · Blue mug, 12 oz
MUG-12 · 0 left · Reorder at 3 · 2026-12-01 13:20 UTC
https://shop.example/products/mug-12
```

Each product has its own reorder point. If the count goes straight from eight to zero, you get only the sellout warning. Any positive count resets that warning. A new low-stock warning requires a refill **above** the reorder point first.

**Working from CSV files?** [Compare two stock exports offline](../import/compare/). Check which shop sold out and which counts need a second look before importing.

## When is the mug really 30% off?

You set a $40 reference price and want at least 30% off. **$28.01 misses by one cent.** The $27 offer is sold out. The first qualifying offer is $28 at 12:20 UTC.

```text
At least 30% off USD 40.00 · Blue mug, 12 oz
USD 28.00 · 2026-12-01 12:20 UTC
https://shop.example/products/mug-12
```

[Open the six checks in discount.csv](discount.csv) · [Order a Telegram monitor](https://promotedby.ai/marketplace/telegram-alerts-when-a-price-or-stock-level-chan-2dyw)

| UTC | In stock | USD | Decision |
|---|---|---|---|
| 12:00 | Yes | 40.00 | Save the first reading |
| 12:05 | Yes | 28.01 | The discount is 29.975% |
| 12:10 | No | 27.00 | Sold out |
| 12:15 | Unknown | 28.00 | Wait for stock confirmation |
| 12:20 | Yes | 28.00 | Preview once at exactly 30% off |
| 12:25 | Yes | 26.00 | Already qualifies, stay quiet |

You choose a fixed reference price for each product. Further drops use that same reference. A confirmed sellout or a smaller discount resets the alert. The preview uses fictional data and stays on your machine.

## When can you buy the mug for less than $25?

At 11:05 the mug costs $24 but the shop has none left. At 11:10 it returns at exactly $25. The first confirmed offer below your target arrives at **11:20 UTC**.

```text
In stock below USD 25.00 · Blue mug, 12 oz
USD 24.50 · 2026-12-01 11:20 UTC
https://shop.example/products/mug-12
```

[Check all six readings in price.csv](price.csv)

| UTC | In stock | USD | Decision |
|---|---|---|---|
| 11:00 | Yes | 28.00 | Save the first reading |
| 11:05 | No | 24.00 | Sold out |
| 11:10 | Yes | 25.00 | Exactly at the target |
| 11:15 | Unknown | 24.50 | Wait for a stock reading |
| 11:20 | Yes | 24.50 | Preview the alert once |
| 11:25 | Yes | 23.00 | Already below target |

The next alert needs another change. A confirmed sellout or a price of $25 or more resets the alert. Missing fields and repeated checks leave it alone.

## What if you only care about restocks?

The blue mug sells out at 10:15. Five minutes later it returns at a lower price. This is the only preview the [monitor](watch.py) produces.

```text
Back in stock · Blue mug, 12 oz
USD 24.50 · 2026-12-01 10:20 UTC
https://shop.example/products/mug-12
```

[Open the check history as CSV](history.csv)

| UTC | In stock | USD | What happened |
|---|---|---|---|
| 10:00 | Yes | 28.00 | Save the first reading |
| 10:05 | Unknown | 28.00 | The feed omitted availability. Keep the last confirmed state |
| 10:10 | Yes | 28.00 | Still available. Stay quiet |
| 10:15 | No | 28.00 | Sold out. Wait for a restock |
| 10:20 | Yes | 24.50 | Create one preview, even after replaying the check |
| 10:25 | Yes | 24.50 | Still available. Stay quiet |

## Try it locally

Run these commands from the repository root with Python 3.10 or newer.

```sh
python3 -B stock/watch.py --inventory
python3 -B stock/watch.py --inventory --history
python3 -B stock/watch.py --discount
python3 -B stock/watch.py --discount --history
python3 -B stock/watch.py --price
python3 -B stock/watch.py --price --history
python3 -B stock/watch.py
python3 -B stock/watch.py --history
python3 -B -m unittest -v test_stock
```

Each check reopens a temporary SQLite file. The first complete reading sets a baseline. The monitor compares later checks with the last complete reading for that product. It rejects a conflicting retry or a late reading that would rewind the history.

Pick one rule per product. To change a rule, start a fresh history. Inventory checks use only the unit count. The other three rules require a stock flag and a price in cents.

- `observe(path, "MUG-12", when, {"units": 3}, reorder_at=3)` uses a whole number of units on hand and a positive reorder point. A missing, negative or non-integer count leaves the previous state intact. The CSV shows the count and reorder point.
- `observe(..., discount=Discount(4000, 30))` checks for at least 30% off $40. The comparison uses integer cents before rounding. The CSV includes the reference and minimum percentage for products with a discount rule.
- `observe(..., below_cents=2500)` checks for a price strictly below $25.
- `observe(...)` without a rule tracks restocks.

The shop, product link and checks are fictional. This offline demo tests the decision to create a preview. It makes no network requests and sends no messages.

## Get alerts from your own feed

[Order a Telegram monitor for one JSON feed](https://promotedby.ai/marketplace/telegram-alerts-when-a-price-or-stock-level-chan-2dyw). Choose one rule for up to 100 products. For inventory alerts, identify the count field and supply a reorder point per item. For discount alerts, send each item's reference price and minimum whole percentage. For fixed price alerts, send a price limit per item. Include a sample response, the documented rate limit and the fields for the product name and link. You run the monitor and set the bot token on your server. The monitor never places an order.
