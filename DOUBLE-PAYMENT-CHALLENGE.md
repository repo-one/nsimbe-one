# The Double Payment Challenge

**Kestrel appears twice in the bank file. Would you call the supplier for a refund?**

*This is a fictional accounting exercise. All figures belong to the example company. There’s no prize or payment for taking part.*

You’re checking the October 2026 bank reconciliation for Marrenby Construction UK Ltd. The cash book shows one payment to Kestrel Scaffolding. The imported bank file shows two.

| Record | Date | Payment reference | Money out |
|---|---|---|---:|
| Cash book · L2 | 6 Oct | `PAY-UK-3301` | £18,450 |
| Bank file · S02 | 6 Oct | `PAY-UK-3301` | £18,450 |
| Bank file · S03 | 6 Oct | `PAY-UK-3301` | £18,450 |

The supplier name, date, reference and amount all match. **What would prove whether the money left the bank twice?**

<details>
<summary><strong>Inspect the bank evidence</strong></summary>

The payment reference came from Marrenby. The bank also assigned its own transaction ID.

| Check | Result |
|---|---:|
| Bank transaction ID on S02 | `BT-1002` |
| Bank transaction ID on S03 | `BT-1002` |
| Closing balance using all 11 imported rows | £1,592,947.13 |
| Closing balance on the bank statement | £1,611,397.13 |

**Which action would you take?**

- **A.** Ask Kestrel to return a second payment.
- **B.** Flag S03 as a duplicate import and match S02 to the cash book.
- **C.** Record another payment in the cash book so it agrees with the file.

</details>

<details>
<summary><strong>Reveal the answer and check the balance</strong></summary>

**B. One payment appeared twice in the import.** Both rows carry the same bank transaction ID. There’s a second check you can do without calling Kestrel.

| Rebuild the statement | Amount |
|---|---:|
| Closing balance using all 11 rows | £1,592,947.13 |
| Add back the repeated debit | +£18,450.00 |
| **Closing balance using 10 rows** | **£1,611,397.13** |
| **Difference from the bank statement** | **£0.00** |

Flag S03 and exclude it from the calculation. Match S02 to L2. The cash book already records the one payment that went out. A second entry would understate cash, and there’s no refund to request.

</details>

<details>
<summary><strong>One more call · Would you match the Northgate payment automatically?</strong></summary>

On 14 October, the bank and the cash book both show a payment of £7,320 to Northgate Plant Hire. The bank says `PAY-UK-3320`. The cash book says `PAY-UK-3302`.

**Would you let the system match them automatically?**

<details>
<summary><strong>Check the decision</strong></summary>

**Send it for manual review.** The last two digits have swapped places. Nsimbe One flags the reference mismatch. In this case the reviewer confirmed the transposition and recorded the reason for matching the two entries. The amount and date alone were insufficient.

</details>
</details>

---

Check the Nsimbe One [cash book and imported rows](https://github.com/repo-one/nsimbe-one/blob/0fa23e7f111e923f9acbc5794f3b8966f9b054d2/docs/financial-rules/bar/scenario-D.md#L13-L34) and [matching rules and calculations](https://github.com/repo-one/nsimbe-one/blob/0fa23e7f111e923f9acbc5794f3b8966f9b054d2/docs/financial-rules/bar/scenario-D.md#L43-L62).
