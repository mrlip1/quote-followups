# What if Google Sheets is down when a customer books?

**The 13:00 appointment stays booked. When the sheet comes back, the team sees one row.** In this offline demo the customer submits twice. The first upload fails. The second reaches the sheet, but the reply never arrives.

| Step | Bookings | Sheet rows |
|---|---:|---:|
| Sheet offline | 1 | 0 |
| Reply lost | 1 | 1 |
| Retry after restart | 1 | 1 |
| Someone books 14:00 | 2 | 2 |

[Check the four counts](recovery.csv) · [Try the calendar](#try-the-three-day-calendar) · [Order a mobile booking page with Telegram alerts for $200](https://promotedby.ai/marketplace/a-booking-page-and-telegram-alerts-for-one-local-fs4s)

Ask for a one-way Google Sheets log with your booking page. It’s included in the price. You provide a dedicated tab and configure access on your server. Send just your hours, time zone, booking limits, service prices, durations and cleanup times. Use fictional customer details.

## Why does the retry leave just one row?

The calendar saves appointment B-41 and its log entry together. A retry with the same ID keeps that booking. The uploader writes the confirmation to row 2 every time until it reads back the expected values. A new appointment gets row 3.

| Booking | Event | Start | Finish | Room free |
|---|---|---|---|---|
| B-41 | booked | 13:00 | 13:50 | 14:00 |
| B-42 | booked | 14:00 | 14:50 | 15:00 |

Run `python3 -B -m booking.sheet` from the repository root with Python 3.10+. Compare the output with [recovery.csv](recovery.csv). After the restart, `awaiting_confirmation` drops to zero while `sheet_rows` stays at one. Run `python3 -B -m unittest -v test_sheet` to check a lost reply, a move, a cancellation and a booking that arrives during an upload.

The [example](sheet.py) uses a real SQLite calendar for one fictional day and simulates [Google Sheets range updates](https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values/update). No Google account, network calls or messages are involved. The phone demo below runs separately.

The tab records events. A cancellation adds a row. Moving a visit records a cancellation and a new booking. Keep the original rows in place and sort a copy if needed. Use the calendar to check current availability, especially while uploads are pending.

## Can I stop after two bookings on Saturday?

**Yes, even if there are still hours free.** A solo portrait at 13:00 fills the second and last Saturday spot. Switch to a portrait for two. The studio has two free hours at 14:00, but both services share the same daily limit. The calendar offers Monday at 13:00.

[<img src="limit-390.png" width="300" alt="Saturday has reached its two-session limit. The calendar offers Monday at 13:00.">](limit-390.png) [<img src="receipt-390.png" width="300" alt="The customer sees a 14:40 finish. Staff see cleanup until 15:00.">](receipt-390.png)

## Try the three-day calendar

Save [studio.html](https://raw.githubusercontent.com/mrlip1/quote-followups/main/booking/studio.html) and open it in a browser. The demo works offline with fictional appointments. Each new booking lasts until you reload the page. No account, contact details, payment or messages are involved.

1. Leave **One person** and **Sat 16** selected. Confirm 13:00, then choose **Check remaining times**. Saturday has reached its limit of two visits. The next solo opening is Sunday at 10:00.
2. Choose **Two people**. [Sunday has room for one more booking](no-slot-390.png), but no gap fits a 100-minute visit and 20 minutes of cleanup.
3. Select **Try Mon 18 Jan at 13:00**. Check the time and $145 price, then select **Confirm demo booking**. The customer finishes at 14:40. The Telegram preview shows staff when cleanup ends.
4. Select **Check remaining times**, then **One person**. Monday has one booking left. Choose either 11:00 or 15:00. Confirm one and both options close.

The studio opens from 10:00 to 16:00 London time, with lunch from noon to 13:00. Saturday allows two visits, Sunday and Monday three each. The table shows the choices before you book.

| January 2027 | One person | Two people |
|---|---|---|
| Sat 16 | 10:00, 13:00, 14:00, 15:00 | 13:00, 14:00 |
| Sun 17 | 10:00, 13:00, 15:00 | None |
| Mon 18 | 11:00, 13:00, 14:00, 15:00 | 13:00, 14:00 |

I checked all 36 choices against the [SQLite calendar](slots.py), using one database per test. The browser demo runs in one tab. The Python tests below cover simultaneous requests.

## What happens if two people take different times for the last booking?

Only one gets a confirmation. The calendar checks the count and saves the visit in the same transaction. Each booking uses one place, including a session for two. Lunch and cleanup use time without adding a visit.

Run `python3 -B booking/slots.py --limit` to replay Saturday. Moving the 11:00 visit to 10:00 keeps the count at two. Cancelling that visit frees a place for a 14:00 portrait for two. The [test for simultaneous requests](../test_booking.py) uses separate database connections for a 10:00 solo visit and a 13:00 double session.

## Can customers see every time on a phone?

**All six times fit at 390 px.** Start with a fresh page. On Saturday the 11:00 session is taken and the studio closes for lunch at noon. Select 13:00 for one person and the page shows a 13:50 finish.

[Phone screenshot](studio-390.png) · [Desktop screenshot](studio-1440.png) · [Read the source](studio.html)

## How would you spot a cut-off time?

[Compare the 15:00 button when it fits](valid-390.png) with [a deliberately stretched grid](control-390.png). On the same phone screen, two buttons extend past the right edge. The desktop screenshot alone would miss this problem.

| Viewport in CSS pixels | Page width | Extra width | After forcing a 412 px grid |
|---|---:|---:|---:|
| 390 × 844 | 390 px | 0 px | 432 px page, 42 px extra |
| 1440 × 900 | 1440 px | 0 px | 1440 px page, 0 px extra |

To repeat the check, open the local file in Chromium at each size, at 100% zoom and a device scale factor of 1. Select 15:00, then run this in the console. The test changes only the open page and restores its layout.

```js
const root = document.documentElement;
const grid = document.getElementById("times");
function measure() {
  const client = root.clientWidth;
  const page = root.scrollWidth;
  return { client, page, extra: Math.max(0, page - client) };
}
console.table([measure()]);
grid.style.minWidth = "412px";
console.table([measure()]);
grid.style.removeProperty("min-width");
console.table([measure()]);
```

[See how a 390 px page can hide 62 px of two buttons](edges/). Compare the same calendar before and after removing the minimum width, with six screenshots and three Playwright reports.

Tested in Chromium 159 on Linux. I also checked that the six labels fit at widths of 320, 360, 480, 760, 761 and 1024 px. A page width check alone can miss clipped text inside a button.

## Can I block lunch without moving a customer?

**Yes.** Your 11:00 visit ends at 11:50. Cleanup takes ten minutes, so you can close the calendar from noon to 13:00. The next customer can book at 13:00.

| Someone tries to… | What happens |
|---|---|
| Start lunch early at 11:55 | The calendar keeps the last five minutes for cleanup |
| Block noon to 13:00 | The team gets the full hour |
| Move the 11:00 visit to 11:05 | The visit stays at 11:00 because cleanup would run into lunch |
| Book 12:30–13:00 | That time stays closed until a staff member reopens it |
| Book 12:30 after the team reopens lunch | The customer gets the slot, even if the original block request arrives again |

Run `python3 -B booking/slots.py --blocks` to replay this example locally. It uses one fictional day and sends no messages.

## When can the next customer book after cleanup?

**At 11:00.** A 50-minute visit starts at 10:00. The customer leaves at 10:50 and the team has ten minutes to reset the room.

| Request | What the calendar does |
|---|---|
| Book the next customer at 10:50 | Keeps that time for cleanup |
| Book them at 11:00 | Confirms 11:00–11:30 |
| Move the first visit to 10:05 | Keeps 10:00 because cleanup would run until 11:05 |
| Move it to 11:30 | Confirms 11:30–12:20 and reserves cleanup until 12:30 |
| Book the next visit at 12:20 | Keeps the room closed until 12:30 |

Run `python3 -B booking/slots.py --buffer` for the full cleanup example.

## Can I move my appointment without losing it?

**Yes. If the new slot is busy, the original booking stays in the calendar.** In this example, the services have no cleanup time. A customer has an hour booked at 10:00. Another visit runs from 11:00 to 11:30.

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
python3 -B booking/slots.py --blocks
python3 -B booking/slots.py --limit
python3 -B -m unittest -v test_booking
```

[The example](slots.py) starts two workers together, each using a separate connection to the same temporary SQLite file. A writer takes the lock before checking availability. A separate read checks which booking was actually saved. Either customer can win.

Set cleanup time when you book. For example, `reserve(path, "A", 600, 650, buffer=10)` keeps the customer’s end time at 10:50 and blocks the room through 10:59. A cancellation frees both intervals. Visits booked before this option was added keep a zero-minute buffer.

Run `initialize(path)` on an existing demo database before using the new code. Each database holds one day. It starts without a limit. Set `set_daily_limit(path, 2)` for two appointments across all services, or pass `None` to lift the limit. A lower limit keeps existing visits and stops new ones until the active count falls below it.

For a move, pass the original request ID, a fresh ID and the new start in minutes after midnight. The duration and cleanup time stay the same. Both must fit within the day. Retry a successful move with the same IDs and start. Use the replacement ID for any later change. The [tests](../test_booking.py) include competing moves, a simulated write failure and a retry after cancellation.

To block lunch, call `block_time(path, "lunch", 720, 780)`. Use `0, 1440` for a whole day. An existing visit, cleanup interval or active block prevents an overlapping block. If a customer and a staff member claim the same time together, only the first write succeeds. To reopen lunch, call `release_time(path, "lunch")`. Use a fresh ID to close it again. Staff blocks are separate from visits, so cancelling a visit cannot reopen lunch.

The Python example covers one calendar and one fictional day. It makes no network requests, opens no real appointments and sends no messages.

## What's included in the mobile booking page?

Customers can book one of up to ten services, each with its own optional cleanup time. Set a shared booking limit for each day. If a day is full, customers can jump to the first later opening in the booking window and confirm it. Your team can block and reopen time, view bookings and move or cancel visits. You get the source, setup instructions and tests for competing requests. You control hosting and add the Telegram bot token on your server.
