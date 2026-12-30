"""Day 9 data-quality checks (audit, controls, period close, access, compliance); run by
`run_data_quality`.

1. Close controls: every company has exactly nine active close controls CC1..CC9 in order, each
   automated with a known evaluator and bindings that resolve (CC2 and CC3 to a bank account of the
   company, CC4/CC5/CC8 to a chart account; CC3 may be unbound only where the company has no
   foreign-currency bank account). PASS on the seed.
2. Approval matrix bands: every company x matrix document type has bands covering 0 to infinity
   with no gap and no overlap. PASS on the seed.
3. Approval matrix roles: each lower band (from 0) names exactly the roles that hold the document's
   approve permission in the seeded grants, and each upper band names only FD or GROUP_FD that
   hold it. PASS on the seed.
4. Segregation of duties: rules exist, every rule names permissions in the catalogue, and the live
   conflict report has zero unmitigated conflicts. PASS on the seed.
5. Compliance occurrences: every obligation has occurrences inside FY2026/27 and none outside it.
   PASS on the seed.
6. Day 9 workflow tables (attempts, control tests, sign-offs, evidence, attachments, findings,
   actions, backups) are empty after the seed. PASS on the seed.
7. `audit_logs` is empty after the seed (the seed writes no audit row). PASS on the seed.

Checks 6 and 7 are about the seed: they FAIL on a database in use, the same convention as the
ledger-starts-empty check. The tests corrupt the data to show every check can fail.
"""

import json
from collections import defaultdict
from collections.abc import Callable
from dataclasses import replace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import Base
from app.demo_data.validation import (
    DAY9_WORKFLOW_TABLES,
    CheckResult,
    _count,
    _result,
)
from app.models import (
    ApprovalMatrix,
    AuditLog,
    BankAccount,
    ChartOfAccount,
    Company,
    ComplianceCalendar,
    ComplianceObligation,
    ControlRegister,
    Permission,
    Role,
    RolePermission,
    SodRule,
)

CLOSE_CONTROL_CODES = tuple(f"CC{number}" for number in range(1, 10))
BANK_BOUND = {"CC2", "CC3"}
ACCOUNT_BOUND = {"CC4", "CC5", "CC8"}
UPPER_BAND_ROLES = {"GROUP_FD", "FD"}


# --- 1: close controls ----------------------------------------------------------------------


def _parameters(control: ControlRegister) -> dict:
    try:
        value = json.loads(control.parameters)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def check_close_controls(session: Session) -> CheckResult:
    """Each company: CC1..CC9, active, automated, known evaluator, resolvable bindings."""
    from app.engines.controls.evaluators import EVALUATORS

    failures: list[str] = []
    companies = session.scalars(select(Company).order_by(Company.id)).all()
    chart = {account.code for account in session.scalars(select(ChartOfAccount))}
    banks = session.scalars(select(BankAccount).order_by(BankAccount.id)).all()
    for company in companies:
        label = company.code
        controls = session.scalars(
            select(ControlRegister)
            .where(
                ControlRegister.company_id == company.id,
                ControlRegister.category == "close",
                ControlRegister.is_active.is_(True),
            )
            .order_by(ControlRegister.sort_order, ControlRegister.id)
        ).all()
        found = tuple(control.code for control in controls)
        if found != CLOSE_CONTROL_CODES:
            failures.append(
                f"{label}: active close controls are {list(found)}, expected "
                f"{list(CLOSE_CONTROL_CODES)}"
            )
        company_banks = {bank.code: bank for bank in banks if bank.company_id == company.id}
        foreign = [
            bank
            for bank in company_banks.values()
            if bank.is_active and bank.currency_code != company.functional_currency_code
        ]
        for control in controls:
            name = f"{label} {control.code}"
            if control.control_type != "automated" or not control.evaluator:
                failures.append(f"{name}: is not an automated control with an evaluator")
            elif control.evaluator not in EVALUATORS:
                failures.append(f"{name}: evaluator {control.evaluator!r} does not exist")
            parameters = _parameters(control)
            if control.code in BANK_BOUND:
                code = parameters.get("bank_account")
                if code is None and control.code == "CC3" and not foreign:
                    continue  # no foreign-currency bank account: the evaluator passes
                if code is None:
                    failures.append(f"{name}: no bank account bound")
                elif code not in company_banks:
                    failures.append(
                        f"{name}: bank account {code!r} is not a bank account of {label}"
                    )
            elif control.code in ACCOUNT_BOUND:
                account = parameters.get("account")
                if account is None or account not in chart:
                    failures.append(f"{name}: account {account!r} is not in the chart of accounts")
    return _result(
        "Close controls per company", len(companies) * len(CLOSE_CONTROL_CODES), failures
    )


# --- 2 and 3: approval matrix ------------------------------------------------------------------


def _matrix_document_types():
    from app.demo_data.access_controls import DOCUMENT_TYPES

    return DOCUMENT_TYPES


def check_approval_matrix_bands(session: Session) -> CheckResult:
    """Every company x document type: bands start at 0, touch without a gap or overlap, and the
    last band has no upper limit. One stated exception: where neither FD nor GROUP_FD holds the
    document's approve permission there is no upper band to seed (nobody may be granted a
    permission above the threshold), so the lower band is the last and the type fails closed above
    it (`approval_matrix_missing`); such types are named in the note."""
    failures: list[str] = []
    holders = _holders(session)
    fail_closed: set[str] = set()
    document_types = _matrix_document_types()
    known = {doc.code for doc in document_types}
    companies = session.scalars(select(Company).order_by(Company.id)).all()
    bands: dict[tuple[int, str], list[ApprovalMatrix]] = defaultdict(list)
    for band in session.scalars(
        select(ApprovalMatrix).order_by(ApprovalMatrix.company_id, ApprovalMatrix.min_amount_minor)
    ):
        bands[(band.company_id, band.document_type)].append(band)
    for company_id, document_type in sorted(bands):
        if document_type not in known:
            failures.append(f"company {company_id}: unknown document type {document_type!r}")
    for company in companies:
        for doc in document_types:
            rows = bands.get((company.id, doc.code), [])
            name = f"{company.code} {doc.code}"
            if not rows:
                failures.append(f"{name}: no bands")
                continue
            if rows[0].min_amount_minor != 0:
                failures.append(f"{name}: first band starts at {rows[0].min_amount_minor}, not 0")
            for previous, band in zip(rows, rows[1:], strict=False):
                if previous.max_amount_minor is None:
                    failures.append(f"{name}: a band follows an open-ended band")
                elif band.min_amount_minor != previous.max_amount_minor + 1:
                    failures.append(
                        f"{name}: gap or overlap between {previous.max_amount_minor} and "
                        f"{band.min_amount_minor}"
                    )
            if rows[-1].max_amount_minor is not None:
                if len(rows) == 1 and not (UPPER_BAND_ROLES & holders.get(doc.permission, set())):
                    fail_closed.add(doc.code)
                else:
                    failures.append(f"{name}: last band stops at {rows[-1].max_amount_minor}")
    result = _result(
        "Approval matrix covers every amount",
        len(companies) * len(document_types),
        failures,
    )
    if fail_closed and not failures:
        note = (
            f"{', '.join(sorted(fail_closed))}: no FD or GROUP_FD holds the approve permission, "
            "so no upper band is seeded and an amount above the threshold fails closed"
        )
        return replace(result, note=note)
    return result


def _holders(session: Session) -> dict[str, set[str]]:
    """Role codes holding each permission code, from the seeded grants."""
    holders: dict[str, set[str]] = defaultdict(set)
    for role_code, permission_code in session.execute(
        select(Role.code, Permission.code)
        .select_from(RolePermission)
        .join(Role, Role.id == RolePermission.role_id)
        .join(Permission, Permission.id == RolePermission.permission_id)
    ):
        holders[permission_code].add(role_code)
    return holders


def check_approval_matrix_roles(session: Session) -> CheckResult:
    """The lower band of each document type is today's approver roles exactly (the holders of the
    document's approve permission); an upper band is FD / GROUP_FD only, who hold it."""
    failures: list[str] = []
    holders = _holders(session)
    companies = {company.id: company.code for company in session.scalars(select(Company))}
    document_types = _matrix_document_types()
    checked = 0
    for company_id, code in sorted(companies.items()):
        for doc in document_types:
            rows = session.scalars(
                select(ApprovalMatrix)
                .where(
                    ApprovalMatrix.company_id == company_id,
                    ApprovalMatrix.document_type == doc.code,
                )
                .order_by(ApprovalMatrix.min_amount_minor)
            ).all()
            if not rows:
                continue  # reported by the bands check
            checked += 1
            name = f"{code} {doc.code}"
            permission_holders = holders.get(doc.permission, set())
            for band in rows:
                try:
                    roles = json.loads(band.approver_roles)
                except ValueError:
                    failures.append(f"{name}: approver roles are not JSON")
                    continue
                if band.min_amount_minor == 0:
                    if set(roles) != permission_holders or len(roles) != len(set(roles)):
                        failures.append(
                            f"{name}: lower band roles {sorted(roles)} differ from the holders "
                            f"of {doc.permission} {sorted(permission_holders)}"
                        )
                else:
                    extra = set(roles) - (UPPER_BAND_ROLES & permission_holders)
                    if not roles or extra:
                        failures.append(
                            f"{name}: upper band roles {sorted(roles)} are not FD or GROUP_FD "
                            f"holding {doc.permission}"
                        )
    return _result("Approval matrix roles equal permission holders", checked, failures)


# --- 4: segregation of duties --------------------------------------------------------------------


def check_sod_conflicts(session: Session) -> CheckResult:
    """The rules exist and name real permissions; the live report holds no unmitigated conflict."""
    from app.engines.access.sod import sod_conflicts, unmitigated

    failures: list[str] = []
    rules = session.scalars(select(SodRule).order_by(SodRule.code)).all()
    if not rules:
        failures.append("no segregation-of-duties rules are seeded")
    catalogue = set(session.scalars(select(Permission.code)))
    for rule in rules:
        for permission in (rule.permission_a, rule.permission_b):
            if permission not in catalogue:
                failures.append(f"rule {rule.code}: permission {permission!r} does not exist")
    try:
        conflicts = unmitigated(sod_conflicts(session))
    except (KeyError, LookupError, ValueError) as error:  # damaged assignments or companies
        failures.append(f"the conflict report cannot be computed: {type(error).__name__}: {error}")
        conflicts = []
    for conflict in conflicts:
        failures.append(
            f"unmitigated conflict: {conflict.username} in {conflict.company_code} holds "
            f"{conflict.permission_a} and {conflict.permission_b} ({conflict.rule_code})"
        )
    return _result("Segregation of duties conflicts", len(rules), failures)


# --- 5: compliance occurrences -----------------------------------------------------------------


def check_compliance_occurrences(session: Session) -> CheckResult:
    """Every obligation has occurrences for FY2026/27: at least one falls due inside the financial
    year and none before it (the last month-end close, for September 2027, falls due in the first
    week of October 2027, so the end is not bounded)."""
    from app.demo_data.compliance import WINDOW_END, WINDOW_START

    failures: list[str] = []
    obligations = session.scalars(
        select(ComplianceObligation).order_by(ComplianceObligation.id)
    ).all()
    if not obligations:
        failures.append("no compliance obligations are seeded")
    occurrences: dict[int, list[ComplianceCalendar]] = defaultdict(list)
    for row in session.scalars(select(ComplianceCalendar).order_by(ComplianceCalendar.id)):
        occurrences[row.obligation_id].append(row)
    for obligation in obligations:
        rows = occurrences.get(obligation.id, [])
        name = f"obligation {obligation.code} (company {obligation.company_id})"
        if not rows:
            failures.append(f"{name}: no occurrences for FY2026/27")
        for row in rows:
            if row.company_id != obligation.company_id:
                failures.append(f"{name}: occurrence {row.period_label} is another company's")
            if row.due_date < WINDOW_START:
                failures.append(
                    f"{name}: occurrence {row.period_label} is due {row.due_date}, before FY2026/27"
                )
        if rows and not any(WINDOW_START <= row.due_date <= WINDOW_END for row in rows):
            failures.append(f"{name}: no occurrence falls due inside FY2026/27")
    return _result("Compliance occurrences for FY2026/27", len(obligations), failures)


# --- 6 and 7: empty after the seed ------------------------------------------------------------


def check_day9_workflow_empty(session: Session) -> CheckResult:
    """Attempts, control tests, sign-offs, evidence, attachments, findings, actions and backups
    start empty: people create them through the app."""
    failures = [
        f"{table}: {found} rows after the seed, expected 0"
        for table in DAY9_WORKFLOW_TABLES
        if (found := _count(session, Base.metadata.tables[table]))
    ]
    return _result("Day 9 workflow tables empty", len(DAY9_WORKFLOW_TABLES), failures)


def check_audit_log_empty(session: Session) -> CheckResult:
    """The seed writes no audit row (it is deterministic and the log is insert-only)."""
    found = _count(session, AuditLog)
    failures = [f"audit_logs holds {found} rows after the seed, expected 0"] if found else []
    return _result("Audit log empty after the seed", 1, failures)


DAY9_CHECKS: tuple[Callable[[Session], CheckResult], ...] = (
    check_close_controls,
    check_approval_matrix_bands,
    check_approval_matrix_roles,
    check_sod_conflicts,
    check_compliance_occurrences,
    check_day9_workflow_empty,
    check_audit_log_empty,
)
