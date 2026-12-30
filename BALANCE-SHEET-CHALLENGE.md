# The Balance Sheet Challenge

**Two drafts show the same cash balance but different profits. Which would you sign off?**

*This is a fictional accounting exercise. All figures belong to the example company. There’s no prize or payment for taking part.*

You’re reviewing the October 2026 accounts for Marrenby Construction UK Ltd. Both drafts balance. In both, the team has cleared the suspense account where it temporarily records unidentified receipts.

| October accounts | Draft A | Draft B |
|---|---:|---:|
| Cash at bank | £2,262,972.13 | £2,262,972.13 |
| Total assets | £3,099,622.13 | £3,097,222.13 |
| Total liabilities | £923,555.21 | £923,555.21 |
| Total equity | £2,176,066.92 | £2,173,666.92 |
| **Profit for October** | **£206,086.92** | **£203,686.92** |

On 19 October, Marrenby received a bank credit of £2,400. The statement said only `BACS CREDIT 77812`. The team recorded the receipt in suspense while they traced the sender.

**What would you ask for before choosing A or B?**

<details>
<summary><strong>Open the investigation notes</strong></summary>

At the end of September, Marrenby had a £2,400 refundable site connection deposit with Midlands Grid Connections. The team traced the October receipt to the return of that deposit.

Draft A records the money as income and leaves the deposit on the balance sheet. Draft B removes the deposit from the balance sheet and records no income from the refund.

Pick a draft. Can you explain why the other one still balances?

</details>

<details>
<summary><strong>Reveal the answer and trace the entries</strong></summary>

**Draft B. October profit is £203,686.92.**

When the deposit came back, Marrenby gained £2,400 in cash and gave up its right to collect the same amount. Draft A counts both assets. It also treats the refund as income, overstating profit and equity by £2,400. Both sides of the balance sheet are too high by the same amount.

Here’s how the two entries work in Nsimbe One.

| Entry | Debit | Credit |
|---|---|---|
| Record the unidentified receipt (`D-J2`) | Bank £2,400 | Suspense £2,400 |
| Identify the refund (`H-J5`) | Suspense £2,400 | Deposits receivable £2,400 |

The suspense entries cancel. Cash goes up, the deposit goes down, and the refund adds **£0** to profit.

One way to spot the error is to ask who still owes Marrenby the deposit after the refund.

</details>

<details>
<summary><strong>Would clearing the receipt alone have allowed October to close?</strong></summary>

**No.** Two of the nine checks failed on the first attempt. The receipt was still in suspense and the foreign currency revaluation was awaiting approval. A second person approved the revaluation, and the team posted it before clearing the receipt.

That revaluation adds **£5,644.45** to profit without a new cash receipt. The closing figures include it.

| Profit calculation | Amount |
|---|---:|
| Operating profit | £196,167.47 |
| Realised currency gain | +£1,875.00 |
| Unrealised currency gain | +£5,644.45 |
| **October profit** | **£203,686.92** |

Once both entries are posted, all nine checks pass. Closing the month itself posts no further journal.

</details>

---

*This exercise uses Nsimbe One’s Part 9 data. One draft shows the published figures. The other illustrates a hypothetical accounting error.*

Check the [bank receipt](https://github.com/repo-one/nsimbe-one/blob/0fa23e7f111e923f9acbc5794f3b8966f9b054d2/docs/financial-rules/bar/scenario-D.md#L35), [deposit investigation](https://github.com/repo-one/nsimbe-one/blob/0fa23e7f111e923f9acbc5794f3b8966f9b054d2/docs/financial-rules/bar/scenario-H.md#L45), [currency calculation](https://github.com/repo-one/nsimbe-one/blob/0fa23e7f111e923f9acbc5794f3b8966f9b054d2/docs/financial-rules/bar/scenario-E.md#L31-L37) and [October statements](https://github.com/repo-one/nsimbe-one/blob/0fa23e7f111e923f9acbc5794f3b8966f9b054d2/docs/financial-rules/bar/scenario-H.md#L190-L237).
