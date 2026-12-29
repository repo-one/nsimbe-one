"""Statement definitions as read from the database (plan D6: the mapping is data).

`load_definition` returns a definition with its lines in order and, per line, the chart accounts
mapped to it (and, on the balance sheet, each account's cash-flow role). `coverage` lists every
chart account that a statement does not cover: such an account is never dropped, the statements
show it as "Unmapped accounts" and their integrity block fails.

Account types by statement: the profit and loss covers `income`, `cost_of_sales`, `expense` and
`finance` accounts; the balance sheet covers `asset`, `liability` and `equity` accounts; the cash
flow covers the balance-sheet accounts through their `cash_flow_role` (a cash-flow line code, or
`cash`, or `retained_earnings`).
"""

import json
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.models import ChartOfAccount, ReportDefinition, ReportLine, ReportLineAccount

PL_DEFINITION = "PL-STD"
BS_DEFINITION = "BS-STD"
CF_DEFINITION = "CF-INDIRECT"
DEFINITION_BY_STATEMENT = {"pl": PL_DEFINITION, "bs": BS_DEFINITION, "cf": CF_DEFINITION}

PL_TYPES = ("income", "cost_of_sales", "expense", "finance")
BS_TYPES = ("asset", "liability", "equity")

# Cash-flow roles that are not a cash-flow line: bank accounts (the cash the statement explains)
# and retained earnings (a movement there has no line, so it surfaces as "Unclassified movement").
CASH_ROLE = "cash"
RETAINED_EARNINGS_ROLE = "retained_earnings"
NON_LINE_ROLES = (CASH_ROLE, RETAINED_EARNINGS_ROLE)


@dataclass(frozen=True)
class AccountInfo:
    id: int
    code: str
    name: str
    account_type: str

    @property
    def is_pl(self) -> bool:
        return self.account_type in PL_TYPES


@dataclass(frozen=True)
class MappedAccount:
    account: AccountInfo
    cash_flow_role: str | None


@dataclass(frozen=True)
class LineDef:
    code: str
    label: str
    line_type: str
    sort_order: int
    components: tuple[str, ...]
    always_show: bool
    accounts: tuple[MappedAccount, ...] = ()


@dataclass(frozen=True)
class Definition:
    code: str
    statement: str
    name: str
    lines: tuple[LineDef, ...]

    def line(self, code: str) -> LineDef | None:
        return next((line for line in self.lines if line.code == code), None)

    def mapped_account_ids(self) -> set[int]:
        return {m.account.id for line in self.lines for m in line.accounts}


@dataclass(frozen=True)
class UnmappedAccount:
    code: str
    name: str
    account_type: str
    amount_minor: int = 0
    account_id: int = 0


@dataclass(frozen=True)
class Coverage:
    """Chart accounts not covered, per statement (each list is in account-code order)."""

    pl: list[UnmappedAccount] = field(default_factory=list)
    bs: list[UnmappedAccount] = field(default_factory=list)
    cf: list[UnmappedAccount] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not (self.pl or self.bs or self.cf)


def account_info(account: ChartOfAccount) -> AccountInfo:
    return AccountInfo(account.id, account.code, account.name, account.account_type)


def load_definition(session: Session, code: str) -> Definition:
    """The definition with its lines in order. 409 `report_definition_missing` when not seeded."""
    row = session.scalars(select(ReportDefinition).where(ReportDefinition.code == code)).first()
    if row is None:
        raise DocumentError(
            "report_definition_missing",
            f"Statement definition {code} is not in the database (run the seed).",
            409,
        )
    accounts: dict[int, list[MappedAccount]] = {}
    for line_id, role, account in session.execute(
        select(ReportLineAccount.line_id, ReportLineAccount.cash_flow_role, ChartOfAccount)
        .join(ChartOfAccount, ChartOfAccount.id == ReportLineAccount.account_id)
        .where(ReportLineAccount.definition_id == row.id)
        .order_by(ChartOfAccount.code)
    ):
        accounts.setdefault(line_id, []).append(MappedAccount(account_info(account), role))
    lines = [
        LineDef(
            code=line.code,
            label=line.label,
            line_type=line.line_type,
            sort_order=line.sort_order,
            components=tuple(json.loads(line.components)) if line.components else (),
            always_show=bool(line.always_show),
            accounts=tuple(accounts.get(line.id, ())),
        )
        for line in session.scalars(
            select(ReportLine)
            .where(ReportLine.definition_id == row.id)
            .order_by(ReportLine.sort_order, ReportLine.id)
        )
    ]
    return Definition(code=row.code, statement=row.statement, name=row.name, lines=tuple(lines))


def coverage(session: Session) -> Coverage:
    """Chart accounts that PL-STD, BS-STD (and the cash-flow roles on BS-STD) do not cover."""
    pl = load_definition(session, PL_DEFINITION)
    bs = load_definition(session, BS_DEFINITION)
    pl_ids = pl.mapped_account_ids()
    bs_ids = bs.mapped_account_ids()
    cf_known = {
        line.code
        for line in load_definition(session, CF_DEFINITION).lines
        if line.line_type == "group"
    } | set(NON_LINE_ROLES)
    roles = {m.account.id: m.cash_flow_role for line in bs.lines for m in line.accounts}
    out = Coverage()
    for account in session.scalars(select(ChartOfAccount).order_by(ChartOfAccount.code)):
        item = UnmappedAccount(account.code, account.name, account.account_type)
        if account.account_type in PL_TYPES:
            if account.id not in pl_ids:
                out.pl.append(item)
        elif account.id not in bs_ids:
            out.bs.append(item)
            out.cf.append(item)
        elif roles.get(account.id) not in cf_known:
            out.cf.append(item)
    return out
