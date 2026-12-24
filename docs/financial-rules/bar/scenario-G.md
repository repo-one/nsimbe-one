# Scenario G — Payroll adjustment (bar v2)

October 2026 monthly payroll for three MCUK employees: salary, overtime, allowances, deductions, employer costs and the accounting journal. Conventions: `CONVENTIONS.md`.

> **Statutory payroll is outside the validated scope of this demonstration.** The tax, NIC and pension rules below are illustrative flat rules chosen for the demo. They are not HMRC tax tables, do not handle tax codes, NIC categories, cumulative calculation, higher-rate bands, student loans or auto-enrolment qualifying earnings, and must not be presented as statutory payroll.

Bar items: Day 7, Day 9 (via H), Day 10.

## 1. Fixed inputs

**Run:** `PAYROLL-UK-2026-10`, MCUK, pay period 2026-10-01 to 2026-10-31, pay date **2026-10-28**, GL date 2026-10-28. Net pay paid from 1010 on the pay date. PAYE/NIC and pension liabilities are paid in November (outside October).

**Employees**

| ID | Role | Cost centre | Annual salary | Overtime hours (Oct) | Allowance (monthly) | Post-tax deduction |
|---|---|---|---|---|---|---|
| EMP-UK-0012 | Site Manager, LCT | Operations | £54,000.00 | 12.0 | Site allowance £250.00 | — |
| EMP-UK-0047 | Quantity Surveyor | Commercial | £42,000.00 | 0.0 | Car allowance £400.00 | Season ticket loan repayment £150.00 |
| EMP-UK-0103 | Finance Assistant | Finance | £28,500.00 | 6.5 | — | — |

**Illustrative rules (demo only)** — each component computed per employee and rounded once with `HALF_UP` to the penny. A component that feeds another component is used at its **rounded** value (income tax uses the rounded employee pension; net pay uses the rounded components):

| Component | Rule |
|---|---|
| Monthly salary | annual salary ÷ 12 |
| Hourly rate | annual salary ÷ 1,950 (52 weeks × 37.5 h); not rounded |
| Overtime | overtime hours × 1.5 × hourly rate, rounded once |
| Gross pay | monthly salary + overtime + allowance |
| Employee pension | 5% × gross pay (net pay arrangement: deducted before tax) |
| Employer pension | 8% × gross pay |
| Income tax (illustrative) | 20% × max(0, gross − employee pension − £1,047.50) |
| Employee NIC (illustrative) | 8% × max(0, gross − £1,048.00) |
| Employer NIC (illustrative) | 15% × max(0, gross − £416.67) |
| Other deduction | season ticket loan repayment, reduces 1190 Employee loans |
| Net pay | gross − employee pension − income tax − employee NIC − other deduction |
| Employer cost | gross + employer NIC + employer pension |

## 2. Workings (per employee)

**EMP-UK-0012 (Site Manager)**
- Salary = 54,000.00 ÷ 12 = **4,500.00**
- Hourly = 54,000 ÷ 1,950 = 27.692307…; overtime = 12.0 × 1.5 × 27.692307… = 498.461538… → **498.46**
- Allowance **250.00**; gross = 4,500.00 + 498.46 + 250.00 = **5,248.46**
- Employee pension = 5% × 5,248.46 = 262.423 → **262.42**; employer pension = 8% × 5,248.46 = 419.8768 → **419.88**
- Tax = 20% × (5,248.46 − 262.42 − 1,047.50) = 20% × 3,938.54 = 787.708 → **787.71**
- Employee NIC = 8% × (5,248.46 − 1,048.00) = 8% × 4,200.46 = 336.0368 → **336.04**
- Employer NIC = 15% × (5,248.46 − 416.67) = 15% × 4,831.79 = 724.7685 → **724.77**
- Net = 5,248.46 − 262.42 − 787.71 − 336.04 = **3,862.29**

**EMP-UK-0047 (Quantity Surveyor)**
- Salary = 42,000.00 ÷ 12 = **3,500.00**; overtime **0.00**; allowance **400.00**; gross **3,900.00**
- Employee pension = 5% × 3,900.00 = **195.00**; employer pension = 8% × 3,900.00 = **312.00**
- Tax = 20% × (3,900.00 − 195.00 − 1,047.50) = 20% × 2,657.50 = **531.50**
- Employee NIC = 8% × (3,900.00 − 1,048.00) = 8% × 2,852.00 = **228.16**
- Employer NIC = 15% × (3,900.00 − 416.67) = 15% × 3,483.33 = 522.4995 → **522.50**
- Other deduction **150.00**
- Net = 3,900.00 − 195.00 − 531.50 − 228.16 − 150.00 = **2,795.34**

**EMP-UK-0103 (Finance Assistant)**
- Salary = 28,500.00 ÷ 12 = **2,375.00**
- Overtime = 6.5 × 1.5 × 28,500 ÷ 1,950 = 277,875 ÷ 1,950 = 142.50 exactly → **142.50**
- Allowance 0.00; gross = 2,375.00 + 142.50 = **2,517.50**
- Employee pension = 5% × 2,517.50 = 125.875 → exact half, `HALF_UP` → **125.88**; employer pension = 8% × 2,517.50 = **201.40**
- Tax = 20% × (2,517.50 − 125.88 − 1,047.50) = 20% × 1,344.12 = 268.824 → **268.82** (uses the rounded pension 125.88; the unrounded 125.875 would give 268.825 → 268.83, which is not the bar)
- Employee NIC = 8% × (2,517.50 − 1,048.00) = 8% × 1,469.50 = **117.56**
- Employer NIC = 15% × (2,517.50 − 416.67) = 15% × 2,100.83 = 315.1245 → **315.12**
- Net = 2,517.50 − 125.88 − 268.82 − 117.56 = **2,005.24**

**Totals**

| Component | 0012 | 0047 | 0103 | Total | Total minor |
|---|---|---|---|---|---|
| Salary | 4,500.00 | 3,500.00 | 2,375.00 | 10,375.00 | 1037500 |
| Overtime | 498.46 | 0.00 | 142.50 | 640.96 | 64096 |
| Allowances | 250.00 | 400.00 | 0.00 | 650.00 | 65000 |
| **Gross pay** | 5,248.46 | 3,900.00 | 2,517.50 | **11,665.96** | 1166596 |
| Employee pension | 262.42 | 195.00 | 125.88 | 583.30 | 58330 |
| Income tax | 787.71 | 531.50 | 268.82 | 1,588.03 | 158803 |
| Employee NIC | 336.04 | 228.16 | 117.56 | 681.76 | 68176 |
| Other deductions | 0.00 | 150.00 | 0.00 | 150.00 | 15000 |
| **Net pay** | 3,862.29 | 2,795.34 | 2,005.24 | **8,662.87** | 866287 |
| Employer NIC | 724.77 | 522.50 | 315.12 | 1,562.39 | 156239 |
| Employer pension | 419.88 | 312.00 | 201.40 | 933.28 | 93328 |
| **Employer cost** | 6,393.11 | 4,734.50 | 3,034.02 | **14,161.63** | 1416163 |

Checks: 10,375.00 + 640.96 + 650.00 = 11,665.96 ✓. 11,665.96 − 583.30 − 1,588.03 − 681.76 − 150.00 = 8,662.87 ✓. 11,665.96 + 1,562.39 + 933.28 = 14,161.63 ✓.

Liabilities: PAYE and NIC payable = tax 1,588.03 + employee NIC 681.76 + employer NIC 1,562.39 = **3,832.18**. Pension payable = 583.30 + 933.28 = **1,516.58**.

## 3. Expected journals

The journal is aggregated by account. Cost-centre analysis is in the per-employee table above.

**G-J1 — October payroll PAYROLL-UK-2026-10, GL date 2026-10-28** (all GBP, rate 1.0000)

| # | Account | Dr/Cr | GBP | GBP minor |
|---|---|---|---|---|
| 1 | 6000 Salaries | Dr | 10,375.00 | 1037500 |
| 2 | 6010 Overtime | Dr | 640.96 | 64096 |
| 3 | 6020 Allowances | Dr | 650.00 | 65000 |
| 4 | 6100 Employer NIC | Dr | 1,562.39 | 156239 |
| 5 | 6110 Employer pension contributions | Dr | 933.28 | 93328 |
| 6 | 2210 PAYE and NIC payable | Cr | 3,832.18 | 383218 |
| 7 | 2220 Pension contributions payable | Cr | 1,516.58 | 151658 |
| 8 | 1190 Employee loans | Cr | 150.00 | 15000 |
| 9 | 2230 Net wages payable | Cr | 8,662.87 | 866287 |

Totals: Dr **£14,161.63** = Cr **£14,161.63**.

**G-J2 — Net pay, GL date 2026-10-28**

| # | Account | Dr/Cr | GBP | GBP minor | Dimensions |
|---|---|---|---|---|---|
| 1 | 2230 Net wages payable | Dr | 8,662.87 | 866287 | — |
| 2 | 1010 Bank – GBP operating | Cr | 8,662.87 | 866287 | bank ref BT-1007 |

## 4. Expected outputs

| Figure | Value | Minor |
|---|---|---|
| Gross pay | £11,665.96 | 1166596 |
| Overtime | £640.96 | 64096 |
| Allowances | £650.00 | 65000 |
| Total employee deductions (pension + tax + NIC + other) | £3,003.09 | 300309 |
| Net pay | £8,662.87 | 866287 |
| Employer NIC | £1,562.39 | 156239 |
| Employer pension | £933.28 | 93328 |
| Total employer cost | £14,161.63 | 1416163 |
| PAYE and NIC payable at 31 Oct | £3,832.18 | 383218 |
| Pension payable at 31 Oct | £1,516.58 | 151658 |
| Net wages payable after payment | £0.00 | 0 |
