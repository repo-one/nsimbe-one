# The October Finance Desk

**Four transactions. One question for the finance director. How much did they change the bank balance?**

It’s 31 October 2026 at Marrenby Construction UK Ltd. You have a supplier invoice, a payroll report, a contractor’s timesheet and a customer invoice. Work out which figure from each belongs in the cash book. Then write a one-sentence handover.

*This Nsimbe One exercise uses a fictional company and illustrative payroll rules. There’s no prize or payment for taking part.*

**Choose how to work.** Use a calculator and open each answer below when you’re ready. For instant feedback, open the [interactive worksheet](OCTOBER-WORKSHEET.html), select **Download raw file** and open the saved file in your browser.

## 1 · The steel invoice

On 5 October, Rheinstahl invoiced Marrenby **€125,000** for steel. A euro cost **£0.8650** that day. When the bank paid the supplier on 26 October, a euro cost **£0.8700**. The bank listed its **£25 fee** on a separate line.

**How much left the account for the supplier alone? Should the project manager add the exchange difference to the cost of the steel?**

<details>
<summary><strong>Check the payment and exchange difference</strong></summary>

**£108,750.00 went out.** The supplier received the full invoice amount in euros.

| Calculation | Sterling |
|---|---:|
| Invoice · €125,000 × 0.8650 | £108,125.00 |
| Payment · €125,000 × 0.8700 | £108,750.00 |
| Extra sterling needed to settle the invoice | £625.00 |

Marrenby keeps the steel cost at £108,125 and records a £625 realised exchange loss. The payment already includes that difference. Keep the separate bank fee outside your four transactions.

[Check the supplier record](https://github.com/repo-one/nsimbe-one/blob/cb0255e53ac1c28a5afd44a38ee0e8cf2bc78da9/docs/financial-rules/bar/scenario-A.md#L17-L23) · [Trace the exchange loss](https://github.com/repo-one/nsimbe-one/blob/cb0255e53ac1c28a5afd44a38ee0e8cf2bc78da9/docs/financial-rules/bar/scenario-A.md#L37-L43)

</details>

## 2 · The pay run

On 28 October, Marrenby paid three employees. The payroll report shows a total employer cost of **£14,161.63**. The team will pay the tax, National Insurance and pension balances in November.

| October payroll | Amount |
|---|---:|
| Gross pay | £11,665.96 |
| Employee pension contributions | £583.30 |
| Income tax | £1,588.03 |
| Employee National Insurance | £681.76 |
| Season ticket loan repayment | £150.00 |

**What should the bank show for the transfer to employees? What happened to the loan repayment?**

<details>
<summary><strong>Check the pay run</strong></summary>

**£8,662.87 went out.** The deductions total £583.30 + £1,588.03 + £681.76 + £150.00 = £3,003.09. Subtract that from gross pay of £11,665.96 to get the transfer.

The £150 reduces the amount one employee owes Marrenby. The company recovered it through payroll, so there’s no separate deposit to add to your cash book.

[Check the payroll totals](https://github.com/repo-one/nsimbe-one/blob/cb0255e53ac1c28a5afd44a38ee0e8cf2bc78da9/docs/financial-rules/bar/scenario-G.md#L69-L88) · [Trace the loan and bank entries](https://github.com/repo-one/nsimbe-one/blob/cb0255e53ac1c28a5afd44a38ee0e8cf2bc78da9/docs/financial-rules/bar/scenario-G.md#L103-L115)

</details>

## 3 · The disputed timesheet

Okafor Site Services submitted **160 hours at £62.50 an hour**. The site sign-in records leave **20 hours** unsupported. The project manager disputed those hours and approved the rest. Marrenby paid the approved invoice on 30 October.

**Would you sign off a £10,000 payment? How much should remain open for investigation?**

<details>
<summary><strong>Check the approved hours</strong></summary>

**£8,750.00 went out.** The manager approved 160 − 20 = 140 hours. At £62.50 an hour, those hours support a payment of £8,750.

The other 20 hours are worth £1,250. Keep them on the dispute record. The approved invoice is settled in full.

[Check the timesheet and payment](https://github.com/repo-one/nsimbe-one/blob/cb0255e53ac1c28a5afd44a38ee0e8cf2bc78da9/docs/financial-rules/bar/scenario-B.md#L14-L23)

</details>

## 4 · The customer receipt

Thameside’s invoice is **£500,000**. The contract lets the customer retain **5%** until Marrenby reaches two milestones. Thameside paid the full amount currently due on 30 October. The first certificate releases half the retention on 20 November.

**What arrived in October? Should the credit controller chase the difference, and how much can Marrenby invoice on 20 November?**

<details>
<summary><strong>Check the receipt and the next invoice</strong></summary>

**£475,000.00 came in.** The retention is 5% × £500,000 = £25,000. That leaves £475,000 due, which the customer paid in full. There’s nothing overdue to chase.

Marrenby tracks the £25,000 as a contract asset while it waits for the certificates. The first certificate releases £12,500 for invoicing. That cash arrives on 18 December.

[Check the retention terms](https://github.com/repo-one/nsimbe-one/blob/cb0255e53ac1c28a5afd44a38ee0e8cf2bc78da9/docs/financial-rules/bar/scenario-C.md#L14-L21) · [Follow the two releases](https://github.com/repo-one/nsimbe-one/blob/cb0255e53ac1c28a5afd44a38ee0e8cf2bc78da9/docs/financial-rules/bar/scenario-C.md#L27-L33)

</details>

## 5 · The handover

Write one sentence giving the total cash in, total cash out and net change for **these four transactions only**. If a colleague’s total is £25 lower, which bank line would you check first?

<details>
<summary><strong>Compare your handover with the cash book</strong></summary>

> These four transactions brought in £475,000.00 and paid out £126,162.87, increasing the bank balance by £348,837.13.

| Date | Bank ID | Transaction | Cash in | Cash out |
|---|---|---|---:|---:|
| 26 Oct | `BT-1005` | Rheinstahl | | £108,750.00 |
| 28 Oct | `BT-1007` | Net pay | | £8,662.87 |
| 30 Oct | `BT-1008` | Okafor | | £8,750.00 |
| 30 Oct | `BT-1009` | Thameside | £475,000.00 | |
| | | **Total** | **£475,000.00** | **£126,162.87** |

Check `BT-1006`, the international payment charge. Including that fifth line gives a net increase of **£348,812.13**. The fee belongs in the full bank reconciliation. The director asked about just four transactions.

[Check the four cash book entries](https://github.com/repo-one/nsimbe-one/blob/cb0255e53ac1c28a5afd44a38ee0e8cf2bc78da9/docs/financial-rules/bar/scenario-D.md#L20-L23) · [Find the separate charge](https://github.com/repo-one/nsimbe-one/blob/cb0255e53ac1c28a5afd44a38ee0e8cf2bc78da9/docs/financial-rules/bar/scenario-D.md#L36-L40)

</details>
