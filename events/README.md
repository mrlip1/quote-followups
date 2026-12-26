# Test a quote export before enabling reminders

**Q-502 is the only preview due at 09:00 UTC on December 2.** The same customer replied about Q-501. Booking Q-503 and opting out of reminders for Q-504 stopped the other two.

1. Download the [project ZIP](https://github.com/mrlip1/quote-followups/archive/refs/heads/main.zip), unzip it and open the folder containing `preview.py`.
2. Run `python3 -B preview.py events/sample.json` with Python 3.10 or newer. It needs only the standard library. Compare the result with [the four rows](preview.csv).
3. In a copy of [sample.json](sample.json), change the estimate in event E5 from `Q-501` to `Q-502`. Run the command on that copy. Q-501 should now be the only preview.

## Try your own field names

Use fictional records for **one location**. Start with the flat fields you plan to pass from your CRM, n8n or Make. Rename `estimateId` to `jobNumber` in the event rows and set `"quote": "jobNumber"` in `fields`. The output stays the same. Each of the six names on the right must be different.

| Field | What to supply |
|---|---|
| `event` | Stable event ID. Keep it on a retry, even if the receipt time changes. |
| `kind` | Use `issued`, `replied`, `booked`, `accepted`, `declined`, `changes_requested`, `closed`, `staff_contact` or `opted_out`. |
| `customer` | One ID across all of that customer's estimates. |
| `quote` | One ID per estimate. Omit this field for `opted_out` to stop reminders for the whole customer. |
| `received_at` | Time the event arrived, in UTC to the second, such as `2026-12-01T09:00:00Z`. |
| `consent` | Include only on `issued`. Use the JSON boolean `true` or `false`. Only `true` schedules reminders. |

Use string IDs of up to 48 ASCII letters, digits, hyphens or underscores, starting with a letter or digit. Keep leading zeros. Leave out names, contact details, credentials and all other fields. Supply up to 1,000 events in receipt order in a UTF-8 file up to 1 MiB.

The test checks the queue **once**, at `check_at`, after all events have arrived. It starts fresh each run. Reminders fall 24 and 72 hours after first receipt. A reminder at least 24 hours late expires. `previewed` means the test selected that reminder. Nothing connects to your CRM or sends a message.

If an event fails validation, the command exits with code 2 and prints no CSV. Fix the input and run again. Keep the original export separate from any output file.

Already have a queue in n8n or Make? [Compare one planned batch with this preview for 10 USDC](../import/reminders/). See which rows to hold and what your workflow missed.

[Get the $250 integration](https://promotedby.ai/marketplace/stop-quote-reminders-when-a-customer-replies-or--demc) for a webhook, your timing rules and a persistent queue. Supply one fictional sample per event type, your time zone and the two delays.
