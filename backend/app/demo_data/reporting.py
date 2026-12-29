"""Day 8 statement definitions as DATA (plan D6 and "Statement definitions").

`PL-STD` (profit and loss), `BS-STD` (balance sheet) and `CF-INDIRECT` (cash flow, indirect method):
their lines, line types, subtotal components, `always_show`, the account to line mapping and the
cash-flow role of every balance-sheet account. `seed_report_definitions(session)` writes them into
`report_definitions`, `report_lines` and `report_line_accounts` and is idempotent (a second call
changes nothing; a line or mapping row that is no longer in the data is removed).

Line types (`report_lines.line_type`):
- `accounts`: the sum of one mapped chart account;
- `group`: the sum of several mapped accounts (on the cash flow: the working-capital, investing
  and financing lines, each = minus the movement of the balance-sheet accounts whose
  `cash_flow_role` is the line's code);
- `subtotal`: the sum of the lines named in `components`, in presentation signs;
- `fixed`: computed by the engine by line code (tax, the profit carried between statements, the
  revaluation of cash, opening and closing cash).

Presentation signs (plan): profit and loss income +, costs -, FX net gain +; balance sheet assets
+, liabilities -, equity +; cash flow inflow +. A line whose amount is zero in every column is
hidden unless "show zero lines" is on; lines with `always_show` (subtotals, `tax`, `investing`,
`financing`) are always shown.

Every chart account not covered by the data is reported by `seed_report_definitions` under
`unmapped` (and shown by the statements as "Unmapped accounts"); nothing is silently dropped and
nothing is mapped by guesswork. The mapping is the lead's accounting decision (plan D6); the chart
is Day 7's final 46 accounts.
"""

import json
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.reporting.definitions import (
    BS_DEFINITION,
    CASH_ROLE,
    CF_DEFINITION,
    PL_DEFINITION,
    RETAINED_EARNINGS_ROLE,
    coverage,
)
from app.models import ChartOfAccount, ReportDefinition, ReportLine, ReportLineAccount


@dataclass(frozen=True)
class LineSpec:
    code: str
    label: str
    line_type: str
    accounts: tuple[tuple[str, str | None], ...] = ()  # (chart account code, cash-flow role)
    components: tuple[str, ...] = ()
    always_show: bool = False


def _acct(code: str, label: str, account: str, role: str | None = None) -> LineSpec:
    return LineSpec(code, label, "accounts", ((account, role),))


def _group(code: str, label: str, accounts: tuple[tuple[str, str | None], ...]) -> LineSpec:
    return LineSpec(code, label, "group", accounts)


def _sub(code: str, label: str, *components: str) -> LineSpec:
    return LineSpec(code, label, "subtotal", components=components, always_show=True)


def _fixed(code: str, label: str, *, always_show: bool = False) -> LineSpec:
    return LineSpec(code, label, "fixed", always_show=always_show)


def _roles(role: str | None, *accounts: str) -> tuple[tuple[str, str | None], ...]:
    return tuple((account, role) for account in accounts)


PAYROLL_ACCOUNTS = ("6000", "6010", "6020", "6100", "6110")
OTHER_EXPENSE_ACCOUNTS = ("6200", "6210", "6220", "6300", "6500", "6700", "6800")
BANK_ACCOUNTS = ("1010", "1011", "1012", "1020", "1021", "1022", "1030", "1031", "1040")

PL_LINES: tuple[LineSpec, ...] = (
    _acct("acct_4000", "Contract revenue", "4000"),
    _acct("acct_5100", "Direct materials", "5100"),
    _acct("acct_5200", "Subcontractor costs", "5200"),
    _sub("gross_profit", "Gross profit", "acct_4000", "acct_5100", "acct_5200"),
    _group("payroll_costs", "Payroll costs", _roles(None, *PAYROLL_ACCOUNTS)),
    _acct("acct_6200", "Travel and subsistence", "6200"),
    _acct("acct_6210", "Mileage", "6210"),
    _acct("acct_6220", "Tools, PPE and site sundries", "6220"),
    _acct("acct_6300", "Utilities", "6300"),
    _acct("acct_6500", "Bank charges", "6500"),
    _acct("acct_6700", "Insurance", "6700"),
    _acct("acct_6800", "Depreciation", "6800"),
    _sub(
        "operating_profit",
        "Operating profit",
        "gross_profit",
        "payroll_costs",
        *(f"acct_{code}" for code in OTHER_EXPENSE_ACCOUNTS),
    ),
    _acct("acct_7100", "Realised FX gain (loss)", "7100"),
    _acct("acct_7200", "Unrealised FX gain (loss)", "7200"),
    _sub("profit_before_tax", "Profit before tax", "operating_profit", "acct_7100", "acct_7200"),
    _fixed("tax", "Tax (out of scope)", always_show=True),
    _sub("profit_for_period", "Profit for the period", "profit_before_tax", "tax"),
)

BS_LINES: tuple[LineSpec, ...] = (
    _group(
        "ppe_net",
        "Plant and equipment, net",
        (("1500", "investing"), ("1510", "addback_depreciation")),
    ),
    _sub("non_current_assets", "Non-current assets", "ppe_net"),
    _acct("trade_debtors", "Trade debtors", "1100", "wc_trade_debtors"),
    _acct("contract_asset_retentions", "Contract asset - retentions", "1110", "wc_retentions"),
    _acct("contract_asset_unbilled", "Contract asset - unbilled work", "1150", "wc_contract_asset"),
    _acct("employee_loans", "Employee loans", "1190", "wc_employee_loans"),
    _acct("prepayments", "Prepayments", "1200", "wc_prepayments"),
    _acct("deposits_other_receivables", "Deposits and other receivables", "1210", "wc_deposits"),
    _acct("intercompany_receivable", "Intercompany receivable", "1300", "wc_intercompany"),
    _group("cash_at_bank", "Cash at bank", _roles(CASH_ROLE, *BANK_ACCOUNTS)),
    _sub(
        "current_assets",
        "Current assets",
        "trade_debtors",
        "contract_asset_retentions",
        "contract_asset_unbilled",
        "employee_loans",
        "prepayments",
        "deposits_other_receivables",
        "intercompany_receivable",
        "cash_at_bank",
    ),
    _sub("total_assets", "Total assets", "non_current_assets", "current_assets"),
    _acct("trade_creditors", "Trade creditors", "2100", "wc_trade_creditors"),
    _acct("accruals", "Accruals", "2150", "wc_accruals"),
    _acct("grni", "Goods received not invoiced", "2160", "wc_grni"),
    _acct("paye_nic_payable", "PAYE and NIC payable", "2210", "wc_payroll_liabilities"),
    _acct("pension_payable", "Pension contributions payable", "2220", "wc_payroll_liabilities"),
    _acct("net_wages_payable", "Net wages payable", "2230", "wc_payroll_liabilities"),
    _acct("employee_expenses_payable", "Employee expenses payable", "2240", "wc_employee_expenses"),
    _acct("intercompany_payable", "Intercompany payable", "2300", "wc_intercompany"),
    _acct("suspense", "Suspense", "2900", "wc_suspense"),
    _sub(
        "current_liabilities",
        "Current liabilities",
        "trade_creditors",
        "accruals",
        "grni",
        "paye_nic_payable",
        "pension_payable",
        "net_wages_payable",
        "employee_expenses_payable",
        "intercompany_payable",
        "suspense",
    ),
    _sub("net_assets", "Net assets", "total_assets", "current_liabilities"),
    _acct("share_capital", "Share capital", "3000", "financing"),
    # 3100 plus every P&L-account entry dated before the financial year start (engine rule), so
    # the sheet balances before Day 9's year-end transfer exists.
    _acct(
        "retained_earnings_bf", "Retained earnings brought forward", "3100", RETAINED_EARNINGS_ROLE
    ),
    _fixed("profit_for_period", "Profit for the period"),
    _sub(
        "total_equity", "Total equity", "share_capital", "retained_earnings_bf", "profit_for_period"
    ),
)

WC_LINES = (
    ("wc_trade_debtors", "Increase in trade debtors"),
    ("wc_retentions", "Increase in contract asset - retentions"),
    ("wc_contract_asset", "Increase in contract asset"),
    ("wc_employee_loans", "Decrease in employee loans"),
    ("wc_prepayments", "Decrease in prepayments"),
    ("wc_deposits", "Decrease in deposits and other receivables"),
    ("wc_intercompany", "Increase in intercompany balances"),
    ("wc_trade_creditors", "Increase in trade creditors"),
    ("wc_accruals", "Increase in accruals"),
    ("wc_grni", "Increase in goods received not invoiced"),
    ("wc_payroll_liabilities", "Increase in payroll liabilities"),
    ("wc_employee_expenses", "Increase in employee expenses payable"),
    ("wc_suspense", "Increase in suspense"),
)

CF_LINES: tuple[LineSpec, ...] = (
    _fixed("profit_for_period", "Profit for the period"),
    LineSpec("addback_depreciation", "Add back depreciation", "group"),
    _fixed("less_unrealised_fx_cash", "Less unrealised FX gain on cash (shown below)"),
    *(LineSpec(code, label, "group") for code, label in WC_LINES),
    _sub(
        "net_cash_operating",
        "Net cash from operating activities",
        "profit_for_period",
        "addback_depreciation",
        "less_unrealised_fx_cash",
        *(code for code, _ in WC_LINES),
    ),
    LineSpec("investing", "Investing activities", "group", always_show=True),
    LineSpec("financing", "Financing activities", "group", always_show=True),
    _fixed("unclassified_movement", "Unclassified movement"),
    _sub(
        "net_increase_before_fx",
        "Net increase in cash before FX",
        "net_cash_operating",
        "investing",
        "financing",
        "unclassified_movement",
    ),
    _fixed("fx_effect_cash", "Effect of exchange rate changes on cash"),
    _sub("net_increase_cash", "Net increase in cash", "net_increase_before_fx", "fx_effect_cash"),
    _fixed("cash_opening", "Cash at start of period", always_show=True),
    _fixed("cash_closing", "Cash at end of period", always_show=True),
)

DEFINITIONS: tuple[tuple[str, str, str, tuple[LineSpec, ...]], ...] = (
    (PL_DEFINITION, "pl", "Profit and loss (standard)", PL_LINES),
    (BS_DEFINITION, "bs", "Balance sheet (standard)", BS_LINES),
    (CF_DEFINITION, "cf", "Cash flow (indirect method)", CF_LINES),
)


def _sync_definition(
    session: Session,
    chart: dict[str, ChartOfAccount],
    code: str,
    statement: str,
    name: str,
    specs: tuple[LineSpec, ...],
    missing: set[str],
) -> tuple[int, int]:
    definition = session.scalars(
        select(ReportDefinition).where(ReportDefinition.code == code)
    ).first()
    if definition is None:
        definition = ReportDefinition(code=code, statement=statement, name=name, is_active=True)
        session.add(definition)
        session.flush()
    else:
        definition.statement, definition.name, definition.is_active = statement, name, True

    existing = {
        line.code: line
        for line in session.scalars(
            select(ReportLine).where(ReportLine.definition_id == definition.id)
        )
    }
    wanted = {spec.code for spec in specs}
    stale = [line for line_code, line in existing.items() if line_code not in wanted]
    stale_ids = {line.id for line in stale}
    for row in session.scalars(
        select(ReportLineAccount).where(ReportLineAccount.definition_id == definition.id)
    ):
        if row.line_id in stale_ids:
            session.delete(row)
    session.flush()
    for line in stale:
        session.delete(line)
    session.flush()

    lines: dict[str, ReportLine] = {}
    for index, spec in enumerate(specs, start=1):
        components = list(spec.components) if spec.components else None
        encoded = json.dumps(components) if components else None
        line = existing.get(spec.code)
        if line is None:
            line = ReportLine(definition_id=definition.id, code=spec.code)
            session.add(line)
        line.label, line.line_type = spec.label, spec.line_type
        line.sort_order, line.components = index * 10, encoded
        line.always_show = spec.always_show
        lines[spec.code] = line
    session.flush()

    desired: dict[int, tuple[ReportLine, str | None]] = {}
    for spec in specs:
        for account_code, role in spec.accounts:
            account = chart.get(account_code)
            if account is None:
                missing.add(account_code)
                continue
            desired[account.id] = (lines[spec.code], role)
    rows = {
        row.account_id: row
        for row in session.scalars(
            select(ReportLineAccount).where(ReportLineAccount.definition_id == definition.id)
        )
    }
    for account_id, row in rows.items():
        if account_id not in desired:
            session.delete(row)
    for account_id, (line, role) in desired.items():
        row = rows.get(account_id)
        if row is None:
            session.add(
                ReportLineAccount(
                    definition_id=definition.id,
                    line_id=line.id,
                    account_id=account_id,
                    cash_flow_role=role,
                )
            )
        else:
            row.line_id, row.cash_flow_role = line.id, role
    session.flush()
    return len(specs), len(desired)


def seed_report_definitions(session: Session) -> dict:
    """Write PL-STD, BS-STD and CF-INDIRECT (idempotent; flushes, never commits).

    Returns `{"definitions": 3, "lines": n, "line_accounts": n, "missing_accounts": [codes in the
    data that are not in the chart], "unmapped": {"pl": [...], "bs": [...], "cf": [...]}}` where
    `unmapped` lists the chart account codes the statements do not cover (the data-quality
    coverage check reads it; each must be empty)."""
    chart = {a.code: a for a in session.scalars(select(ChartOfAccount))}
    missing: set[str] = set()
    lines = accounts = 0
    for code, statement, name, specs in DEFINITIONS:
        n_lines, n_accounts = _sync_definition(
            session, chart, code, statement, name, specs, missing
        )
        lines += n_lines
        accounts += n_accounts
    found = coverage(session)
    return {
        "definitions": len(DEFINITIONS),
        "lines": lines,
        "line_accounts": accounts,
        "missing_accounts": sorted(missing),
        "unmapped": {
            "pl": [a.code for a in found.pl],
            "bs": [a.code for a in found.bs],
            "cf": [a.code for a in found.cf],
        },
    }
