# Six stock checks, one alert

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
python3 -B stock/watch.py
python3 -B stock/watch.py --history
python3 -B -m unittest -v test_stock
```

Each check reopens a temporary SQLite file. A complete reading needs a stock flag and a price in cents. The monitor compares it with the last complete reading for that product. It rejects a conflicting retry or a late reading that would rewind the history.

The shop, product link and checks are fictional. This offline demo tests the decision to create a preview. It makes no network requests and sends no messages.

## Get alerts from your own feed

[Order a Telegram monitor for one JSON feed](https://promotedby.ai/marketplace/telegram-alerts-when-a-price-or-stock-level-chan-2dyw). Choose a restock or a price threshold for up to 100 products. Send a sample response, the documented rate limit and the fields for the product name and link. You run the monitor and set the bot token on your server.
