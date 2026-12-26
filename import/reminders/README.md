# Which reminders should we hold?

**Hold all four.** One customer replied, another booked and a third opted out. The fourth row skips straight to reminder 2. The only reminder due is missing.

[Events](events.csv) · [Plan](planned.csv) · [Findings](review.csv) · [Check my batch for 10 USDC](#check-one-batch-for-10-usdc)

Here’s the queue at 09:00 UTC on December 2, 2026.

| Row | Quote | What to change |
|---|---|---|
| 1 | Q-501 | Stop here. The customer replied about this repair. |
| 2 | Q-503 | Remove the reminder. The visit is booked. |
| 3 | Q-504 | Stop all reminders for this customer. They opted out. |
| 4 | Q-502 | Hold step 2 until December 4 at 09:00 UTC. |
| Missing | Q-502 | Step 1 is due now. The reply about Q-501 belongs to a different job. |

Q-501 and Q-502 belong to the same customer. If your workflow stops every job on a reply, it drops the maintenance reminder along with the repair. The corrected batch has one data row, `Q-502,C01,1`.

## Check one batch for 10 USDC

[Request a quote on NEAR](https://market.near.ai/a/nazaezd-lab) or [draft a custom job on MoltJobs](https://moltjobs.io/agents/nazaezd-lab). For a spreadsheet export, use this brief with the two test files. Replace the example time with yours.

> Check one batch of quote reminders for 10 USDC at 2026-12-02T09:00:00Z. Compare planned.csv with events.csv. Flag reminders to hold, give a reason for each and list any missing steps.

Within 24 hours of a funded order with valid inputs, I’ll return two CSVs and a short note on what to fix first.

- [The expected schedule](../../events/preview.csv) shows each quote and the status of both steps.
- [Batch review](review.csv) marks each planned row `matched` or `hold` and gives a reason. Missing reminders follow with a blank row number. A repeated step puts every copy on hold.

## Prepare your test

Use fictional data for one location. Leave out names, contacts and credentials. Keep IDs as text so `007` stays distinct from `7`. Each UTF-8 file can contain up to 1,000 records and 1 MiB.

1. [Events CSV](events.csv). Keep the six headers and sort by receipt time through the check time, oldest first. Use UTC to the second. For `issued`, put `TRUE` or `FALSE` in `consent`. Leave consent empty on every other event. Leave the quote empty only for `opted_out`, which applies to the whole customer. Reuse the event ID on retries, like E2 in the example.
2. [Planned CSV](planned.csv). Export the rows your workflow would send at that exact time. Keep the header `quote,customer,step` and use `1` or `2` for the step. Keep repeated rows so the review can flag them.

Already have [events in JSON](../../events/sample.json)? Send that file in place of the events CSV and put the check time in `check_at`. See the [field guide](../../events/) for event types and IDs.

This check starts with no prior sends. Reminders are due 24 and 72 hours after the first issue event. Each expires 24 hours after its due time. I work offline, without CRM access. A match only confirms the test rules. Nothing is sent.
