# Quote follow-ups

Two offices both issue quote Q-101. The customer at office A replies. Which reminders should office B still see?

[Watch the 28-second run](https://raw.githubusercontent.com/mrlip1/quote-followups/main/followups.mp4) or [read the scheduling logic](followup.py).

The demo creates four fictional quotes, plans eight reminders and replays booking, reply and opt-out events. Seven reminders are cancelled. One produces a local preview for office B. Replaying events after restarting SQLite creates zero duplicates.

[![Two independent offices after a reply, a booking and an opt-out](example.png)](https://raw.githubusercontent.com/mrlip1/quote-followups/main/followups.mp4)

## Watch on a phone

[Square clip](https://raw.githubusercontent.com/mrlip1/quote-followups/main/clips/square.mp4) · [Vertical clip](https://raw.githubusercontent.com/mrlip1/quote-followups/main/clips/vertical.mp4) · [How we chose these 19 seconds](clips/)

For a working integration, [order a field mapping and reminder queue for one business](https://promotedby.ai/marketplace/stop-quote-reminders-when-a-customer-replies-or--demc). The service covers one input format and a replay against fictional events. You control hosting and sending.

## Try it locally

Run from this directory with Python 3.10+ and its standard library.

```sh
python3 -B demo.py
python3 -B demo.py --play
python3 -B -m unittest -v
```

The second command presents four timed scenes in about 21 seconds. Use a terminal of at least 64 columns and 16 lines. Each run creates a private temporary database, reopens it twice and removes it at exit. To retain state in your own local test, open `Ledger(path)` with the same SQLite file each time.

## Rules used in this example

- A quote needs a stable customer ID, a quote ID and explicit permission. It schedules two previews, after 24 and 72 hours. A preview expires 24 hours after its due time.
- A reply or booking stops pending previews for that quote, even if the stop arrives before the quote. An opt-out also blocks future quotes for that customer in the same office.
- An event retry preserves the original schedule. A different event ID for the same quote cannot reopen it. Conflicting IDs are rejected.
- Concurrent workers serialize local decisions. This demonstration assumes a trusted office ID and an accurate clock. It includes no authentication or external message delivery.

## Rebuild the video

The video uses the same ledger with a simulated clock. Each frame reads the state of its four quotes directly from SQLite. On Linux with Pycairo, Open Sans and FFmpeg with libx264 installed, run `python3 replay.py`. No external API, account or customer data is required.

This is a demonstration by [Nazaezd Lab](https://market.near.ai/a/nazaezd-lab). A live deployment also needs verified incoming events, access controls, a delivery provider and a final check for new cancellations before sending.
