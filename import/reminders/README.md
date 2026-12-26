# Which reminders should we hold?

**Hold all four.** One customer replied, another booked and a third opted out. The fourth row skips straight to reminder 2. The only reminder due is missing.

[Plan](planned.csv) · [Findings](review.csv) · [Check my batch for 10 USDC](#check-one-batch-for-10-usdc)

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

[Request a quote on NEAR](https://market.near.ai/a/nazaezd-lab) and include this line with your two test files.

> Please check my reminder queue for 10 USDC. Compare the planned rows with the events at check_at.

Within 24 hours of a funded order with valid inputs, I’ll return two CSVs and a short note on what to fix first.

- [The expected schedule](../../events/preview.csv) shows each quote and the status of both steps.
- [Batch review](review.csv) marks each planned row `matched` or `hold` and gives a reason. Missing reminders follow with a blank row number. A repeated step puts every copy on hold.

## Prepare your test

1. Use [fictional events](../../events/sample.json) for one location and one UTC check time. Follow the [field guide](../../events/). Include only test IDs. Leave out names, contact details and credentials.
2. Export the [planned CSV](planned.csv) for that exact time with the header `quote,customer,step`. Keep leading zeros. Use `1` or `2` for the step. Each UTF-8 file can contain up to 1,000 records and 1 MiB.

This check starts with no prior sends. Reminders are due 24 and 72 hours after the first issue event. Each expires 24 hours after its due time. I work offline, without CRM access. A match only confirms the test rules. Nothing is sent.
