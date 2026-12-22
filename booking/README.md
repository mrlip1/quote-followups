# When can the next customer book?

**At 11:00.** A 50-minute visit starts at 10:00. The customer leaves at 10:50 and the team has ten minutes to reset the room.

| Request | What the calendar does |
|---|---|
| Book the next customer at 10:50 | Keeps that time for cleanup |
| Book them at 11:00 | Confirms 11:00–11:30 |
| Move the first visit to 10:05 | Keeps 10:00 because cleanup would run until 11:05 |
| Move it to 11:30 | Confirms 11:30–12:20 and reserves cleanup until 12:30 |
| Book the next visit at 12:20 | Keeps the room closed until 12:30 |

Run `python3 -B booking/slots.py --buffer` for the full example. [Order a booking page with Telegram alerts](https://promotedby.ai/marketplace/a-booking-page-and-telegram-alerts-for-one-local-fs4s) for one business and calendar. Send your hours, time zone, prices, visit lengths and cleanup minutes per service. Use fictional customer details.

## Can I move my appointment without losing it?

**Yes. If the new slot is busy, the original booking stays in the calendar.** In this second example, the services have no cleanup time. A customer has an hour booked at 10:00. Another visit runs from 11:00 to 11:30.

| The operator tries to… | Result | Customer's appointment |
|---|---|---|
| Move the visit to 10:30 | It would overlap the 11:00 visit | 10:00–11:00 |
| Move it to 11:30 | Confirmed, the 10:00 slot opens up | 11:30–12:30 |
| Repeat the same move after reconnecting | Already moved | 11:30–12:30 |
| Book someone else at 10:00 | Confirmed | 11:30–12:30 |

The move happens in one database transaction. If a write fails halfway through, the original visit stays booked. If two customers ask to move to the same free slot, one moves and the other keeps their original time.

## Two customers choose 10:00. Who gets the appointment?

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
python3 -B booking/slots.py --buffer
python3 -B -m unittest -v test_booking
```

[The example](slots.py) starts two workers together, each using a separate connection to the same temporary SQLite file. A writer takes the lock before checking availability. A separate read checks which booking was actually saved. Either customer can win.

Set cleanup time when you book. For example, `reserve(path, "A", 600, 650, buffer=10)` keeps the customer’s end time at 10:50 and blocks the room through 10:59. A cancellation frees both intervals. Visits booked before this option was added keep a zero-minute buffer.

For a move, pass the original request ID, a fresh ID and the new start in minutes after midnight. The duration and cleanup time stay the same. Both must fit within the day. Retry a successful move with the same IDs and start. Use the replacement ID for any later change. The [tests](../test_booking.py) include competing moves, a simulated write failure and a retry after cancellation.

The example covers one calendar and one fictional day. It makes no network requests, opens no real appointments and sends no messages.

## What's included in the mobile booking page?

Customers can book one of up to ten services, each with its own optional cleanup time. Your team can view, move or cancel visits. You get the source, setup instructions and tests for competing bookings and rescheduling. You control hosting and add the Telegram bot token on your server.
