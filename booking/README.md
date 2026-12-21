# Two customers choose 10:00. Who gets the appointment?

**One booking is saved. The other customer needs a different time.** The booking result comes back after the database commits. A retry with the same request ID can check the original booking without creating a second one.

| Request | Result |
|---|---|
| Two customers ask for 10:00–11:00 at the same time | One confirmed, one unavailable |
| The successful customer retries after a reconnect | Already booked |
| Someone asks for 10:45–11:15 | Unavailable because the visits overlap |
| Someone asks for 11:00–11:30 | Confirmed |
| The office cancels the first booking and the old request arrives again | Still cancelled |
| A new customer asks for 10:00–11:00 | Confirmed |

## Try the conflict check

Run these commands from the repository root with Python 3.10 or later. No account or external packages are required.

```sh
python3 -B booking/slots.py
python3 -B -m unittest -v test_booking
```

[The example](slots.py) starts two workers together, each using a separate connection to the same temporary SQLite file. A writer takes the lock before checking availability. A separate read checks which booking was actually saved. Either customer can win.

The example covers one calendar and one fictional day. It makes no network requests, opens no real appointments and sends no messages.

## Get a booking page for your business

[Order a mobile booking page with Telegram alerts](https://promotedby.ai/marketplace/a-booking-page-and-telegram-alerts-for-one-local-fs4s) for one calendar and up to ten services. Send your hours, time zone, prices and appointment lengths. The package includes source files, setup instructions and a test for competing bookings. You control hosting and add your own bot token on your server.

The [Russian-language studio preview](https://primer.nazaezd.ru/) is a separate visual example. The checks above work offline.
