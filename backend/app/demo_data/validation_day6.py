"""Day 6 data-quality checks (project master data and project-finance integrity); run by
`run_data_quality`.

"Project master data" runs on the seeded data: the 12 projects carry their demo start and planned
completion dates, client customer, project manager and description (project_master.py), and any
project's client and manager belong to the project's company. The other checks are real functions
that run on any database. The seed stores no Day 6 workflow records (budgets, take-ons,
variations, forecasts, WIP, retention releases), so on a fresh seed they report NOT APPLICABLE,
never PASS on empty data; they stay correct when the bar journeys later add Day 6 records in the
e2e database. The tests build the records directly and corrupt them to show every check can fail.
"""

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo_data.project_master import PROJECT_MASTER
from app.demo_data.validation import CheckResult, _result
from app.demo_data.validation_day3 import _result_or_na
from app.models import (
    ChartOfAccount,
    Company,
    Customer,
    CustomerInvoice,
    FinancialPeriod,
    JournalHeader,
    LedgerEntry,
    Project,
    ProjectBudget,
    ProjectBudgetLine,
    ProjectCost,
    ProjectForecast,
    ProjectRetention,
    ProjectRevenue,
    ProjectTakeOn,
    ProjectVariation,
    Role,
    User,
    UserRole,
    WorkInProgress,
)

RETENTION_ACCOUNT = "1110"
RECEIVABLES_ACCOUNT = "1100"
PROJECT_MANAGER_ROLE = "PROJECT_MANAGER"


def _project_label(session: Session, project_id: int) -> str:
    project = session.get(Project, project_id)
    return project.code if project else f"project #{project_id}"


# --- project master data ---------------------------------------------------------------------


def check_project_master_data(session: Session) -> CheckResult:
    """Every project: planned completion is not before the start; the client customer and the
    project manager belong to the project's company (the manager holds PROJECT_MANAGER there).
    The 12 seeded projects carry exactly the demo master data of project_master.py."""
    failures: list[str] = []
    expected = {row[0]: row[1:] for row in PROJECT_MASTER}
    manager_companies: dict[int, set[int | None]] = {}
    for user_id, company_id in session.execute(
        select(UserRole.user_id, UserRole.company_id)
        .join(Role, Role.id == UserRole.role_id)
        .where(Role.code == PROJECT_MANAGER_ROLE)
    ):
        manager_companies.setdefault(user_id, set()).add(company_id)
    projects = session.scalars(select(Project).order_by(Project.code)).all()
    for project in projects:
        label = f"project {project.code}"
        if (
            project.start_on is not None
            and project.planned_completion_on is not None
            and project.planned_completion_on < project.start_on
        ):
            failures.append(
                f"{label}: planned completion {project.planned_completion_on} is before the "
                f"start {project.start_on}"
            )
        customer = (
            session.get(Customer, project.client_customer_id)
            if project.client_customer_id is not None
            else None
        )
        if project.client_customer_id is not None and (
            customer is None or customer.company_id != project.company_id
        ):
            failures.append(f"{label}: its client customer is not a customer of its company")
        manager = (
            session.get(User, project.project_manager_user_id)
            if project.project_manager_user_id is not None
            else None
        )
        if project.project_manager_user_id is not None and (
            manager is None or project.company_id not in manager_companies.get(manager.id, set())
        ):
            failures.append(f"{label}: its project manager is not a PROJECT_MANAGER of its company")
        if project.code not in expected:
            continue
        wanted = expected[project.code]
        found = (
            project.start_on,
            project.planned_completion_on,
            customer.code if customer else None,
            manager.username if manager else None,
            project.description,
        )
        if found != wanted:
            failures.append(f"{label}: master data is {found}, expected {wanted}")
    failures += [
        f"project {code} is missing"
        for code in sorted(expected.keys() - {project.code for project in projects})
    ]
    return _result("Project master data", len(projects), failures)


# --- ledger allocation -----------------------------------------------------------------------


def check_project_allocation(session: Session) -> CheckResult:
    """Every ledger entry that carries a project belongs to a project of the same company."""
    failures: list[str] = []
    rows = session.execute(
        select(LedgerEntry, Project.company_id)
        .outerjoin(Project, Project.id == LedgerEntry.project_id)
        .where(LedgerEntry.project_id.is_not(None))
        .order_by(LedgerEntry.id)
    ).all()
    for entry, project_company_id in rows:
        if project_company_id is None:
            failures.append(f"ledger entry {entry.id}: project #{entry.project_id} does not exist")
        elif project_company_id != entry.company_id:
            failures.append(
                f"ledger entry {entry.id} (journal {entry.journal_id}): project "
                f"{_project_label(session, entry.project_id)} belongs to another company"
            )
    return _result_or_na(
        "Project allocation integrity",
        len(rows),
        failures,
        "no ledger entries carry a project at seed time (none are posted before the bar journeys)",
    )


# --- budgets ---------------------------------------------------------------------------------


def check_project_budget_integrity(session: Session) -> CheckResult:
    """An approved budget's total equals the sum of its lines (all non-negative, one per
    category), and a project has at most one live budget per type."""
    failures: list[str] = []
    budgets = session.scalars(select(ProjectBudget).order_by(ProjectBudget.id)).all()
    live: dict[tuple[int, str], int] = {}
    for budget in budgets:
        label = f"budget #{budget.id} of {_project_label(session, budget.project_id)}"
        if budget.status != "rejected":
            key = (budget.project_id, budget.budget_type)
            live[key] = live.get(key, 0) + 1
        if budget.status != "approved":
            continue
        lines = session.scalars(
            select(ProjectBudgetLine).where(ProjectBudgetLine.budget_id == budget.id)
        ).all()
        total = sum(line.amount_minor for line in lines)
        if total != budget.total_minor:
            failures.append(f"{label}: lines add to {total}, the total is {budget.total_minor}")
        if any(line.amount_minor < 0 for line in lines):
            failures.append(f"{label}: a line is negative")
        if len({line.category for line in lines}) != len(lines):
            failures.append(f"{label}: a category appears twice")
    failures += [
        f"project {_project_label(session, project_id)} has {count} live {kind} budgets"
        for (project_id, kind), count in sorted(live.items())
        if count > 1
    ]
    return _result_or_na(
        "Project budget integrity",
        len(budgets),
        failures,
        "no project budgets exist at seed time (they are prepared and approved in the app)",
    )


# --- take-on ---------------------------------------------------------------------------------


def check_project_take_on_integrity(session: Session) -> CheckResult:
    """An approved take-on is dated in a closed period of the project's company, its cost and
    billed rows belong to the same project and are not negative, and a project has one live
    take-on."""
    failures: list[str] = []
    take_ons = session.scalars(select(ProjectTakeOn).order_by(ProjectTakeOn.id)).all()
    live: dict[int, int] = {}
    for take_on in take_ons:
        project = session.get(Project, take_on.project_id)
        label = f"take-on #{take_on.id} of {_project_label(session, take_on.project_id)}"
        if take_on.status != "rejected":
            live[take_on.project_id] = live.get(take_on.project_id, 0) + 1
        if take_on.status != "approved":
            continue
        period = (
            session.scalars(
                select(FinancialPeriod).where(
                    FinancialPeriod.company_id == project.company_id,
                    FinancialPeriod.start_date <= take_on.take_on_date,
                    FinancialPeriod.end_date >= take_on.take_on_date,
                )
            ).first()
            if project
            else None
        )
        if period is None or period.status != "closed":
            failures.append(
                f"{label}: dated {take_on.take_on_date}, which is not in a closed period of "
                "its company"
            )
        for model, kind in ((ProjectCost, "cost"), (ProjectRevenue, "billed")):
            rows = session.scalars(select(model).where(model.take_on_id == take_on.id)).all()
            if any(row.amount_minor < 0 for row in rows):
                failures.append(f"{label}: a {kind} row is negative")
            if any(row.project_id != take_on.project_id for row in rows):
                failures.append(f"{label}: a {kind} row belongs to another project")
    failures += [
        f"project {_project_label(session, project_id)} has {count} live take-ons"
        for project_id, count in sorted(live.items())
        if count > 1
    ]
    return _result_or_na(
        "Project take-on integrity",
        len(take_ons),
        failures,
        "no project take-ons exist at seed time (they are prepared and approved in the app)",
    )


# --- retention releases ----------------------------------------------------------------------


def check_retention_release_integrity(session: Session) -> CheckResult:
    """A posted retention release is tied to an approved `retention_release` invoice (same
    company, customer, project, number, amount and date) whose posted journal moves 1110 (credit)
    and 1100 (debit) by the release amount."""
    failures: list[str] = []
    releases = session.scalars(select(ProjectRetention).order_by(ProjectRetention.id)).all()
    account_ids = dict(session.execute(select(ChartOfAccount.code, ChartOfAccount.id)).all())
    for release in releases:
        project = session.get(Project, release.project_id)
        label = (
            f"retention release #{release.id} ({release.certificate_number}) of "
            f"{_project_label(session, release.project_id)}"
        )
        if release.release_minor > release.held_before_minor:
            failures.append(f"{label}: releases more than the {release.held_before_minor} held")
        if release.status != "posted":
            continue
        invoice = (
            session.get(CustomerInvoice, release.customer_invoice_id)
            if release.customer_invoice_id is not None
            else None
        )
        if invoice is None:
            failures.append(f"{label} is posted but has no release invoice")
            continue
        name = f"{label}: invoice {invoice.invoice_number}"
        if invoice.invoice_kind != "retention_release":
            failures.append(f"{name} is of kind {invoice.invoice_kind}, not retention_release")
        if invoice.status != "approved":
            failures.append(f"{name} is {invoice.status}, not approved")
        if invoice.invoice_number != release.release_invoice_number:
            failures.append(f"{name} differs from the release invoice number")
        if (invoice.customer_id, invoice.project_id) != (release.customer_id, release.project_id):
            failures.append(f"{name} differs from the release in customer or project")
        if project is None or invoice.company_id != project.company_id:
            failures.append(f"{name} is not an invoice of the project's company")
        if invoice.gross_minor != release.release_minor or invoice.retention_minor != 0:
            failures.append(
                f"{name}: gross {invoice.gross_minor} / retention {invoice.retention_minor} "
                f"is not the release {release.release_minor} with no retention"
            )
        if invoice.invoice_date != release.certificate_date:
            failures.append(f"{name} is dated {invoice.invoice_date}, not the certificate date")
        journal = (
            session.get(JournalHeader, invoice.journal_id)
            if invoice.journal_id is not None
            else None
        )
        if journal is None or journal.status != "posted":
            failures.append(f"{name} has no posted journal")
            continue
        if journal.source != "ar_invoice":
            failures.append(f"{name}: journal {journal.journal_number} source is {journal.source}")
        if journal.gl_date != release.certificate_date:
            failures.append(
                f"{name}: journal {journal.journal_number} is not dated the certificate"
            )
        entries = session.scalars(
            select(LedgerEntry).where(LedgerEntry.journal_id == journal.id)
        ).all()
        retention_entries = [e for e in entries if e.account_id == account_ids[RETENTION_ACCOUNT]]
        held = sum(e.credit_minor - e.debit_minor for e in retention_entries)
        receivable = sum(
            e.debit_minor - e.credit_minor
            for e in entries
            if e.account_id == account_ids[RECEIVABLES_ACCOUNT]
        )
        if held != invoice.functional_gross_minor or receivable != invoice.functional_gross_minor:
            failures.append(
                f"{name}: journal {journal.journal_number} moves 1110 by {held} and 1100 by "
                f"{receivable}, the release is {invoice.functional_gross_minor}"
            )
        company = session.get(Company, invoice.company_id)
        if (
            company is not None
            and invoice.currency_code == company.functional_currency_code
            and held != release.release_minor
        ):
            failures.append(
                f"{name}: 1110 moves by {held}, not the release {release.release_minor}"
            )
        if any(e.project_id != release.project_id for e in retention_entries):
            failures.append(f"{name}: a 1110 entry does not carry the project")
    return _result_or_na(
        "Retention release integrity",
        len(releases),
        failures,
        "no retention releases exist at seed time (they are prepared and approved in the app)",
    )


# --- work in progress ------------------------------------------------------------------------


def check_wip_integrity(session: Session) -> CheckResult:
    """A WIP valuation carries no journal (Day 6 posts none), its position is earned revenue less
    billed, and its period belongs to the project's company and contains the valuation date."""
    failures: list[str] = []
    rows = session.scalars(select(WorkInProgress).order_by(WorkInProgress.id)).all()
    for wip in rows:
        label = f"WIP #{wip.id} of {_project_label(session, wip.project_id)}"
        if wip.journal_id is not None:
            failures.append(f"{label} has journal #{wip.journal_id}: Day 6 posts no WIP journal")
        if wip.contract_position_minor != wip.earned_revenue_minor - wip.billed_minor:
            failures.append(f"{label}: position is not earned revenue less billed")
        project = session.get(Project, wip.project_id)
        period = session.get(FinancialPeriod, wip.period_id)
        if period is None or project is None or period.company_id != project.company_id:
            failures.append(f"{label}: its period is not a period of the project's company")
        elif not period.start_date <= wip.valuation_date <= period.end_date:
            failures.append(f"{label}: valuation date {wip.valuation_date} is outside its period")
    return _result_or_na(
        "WIP valuation integrity",
        len(rows),
        failures,
        "no WIP valuations exist at seed time (they are prepared and approved in the app)",
    )


# --- segregation of duties -------------------------------------------------------------------


def check_project_finance_sod(session: Session) -> CheckResult:
    """On every budget, take-on, variation, forecast, WIP valuation and retention release the
    approver and the rejector are not the preparer, and an approved (or posted) record names its
    approver."""
    failures: list[str] = []
    checked = 0
    for model, kind, final in (
        (ProjectBudget, "budget", "approved"),
        (ProjectTakeOn, "take-on", "approved"),
        (ProjectVariation, "variation", "approved"),
        (ProjectForecast, "forecast", "approved"),
        (WorkInProgress, "WIP valuation", "approved"),
        (ProjectRetention, "retention release", "posted"),
    ):
        for row in session.scalars(select(model).order_by(model.id)):
            checked += 1
            label = f"{kind} #{row.id}"
            if row.status == final and row.approved_by_user_id is None:
                failures.append(f"{label} is {final} but has no approver")
            if row.approved_by_user_id is not None and (
                row.approved_by_user_id == row.prepared_by_user_id
            ):
                failures.append(f"{label} was approved by its preparer")
            if row.rejected_by_user_id is not None and (
                row.rejected_by_user_id == row.prepared_by_user_id
            ):
                failures.append(f"{label} was rejected by its preparer")
    return _result_or_na(
        "Project finance segregation of duties",
        checked,
        failures,
        "no Day 6 project-finance records exist at seed time",
    )


DAY6_CHECKS: tuple[Callable[[Session], CheckResult], ...] = (
    check_project_master_data,
    check_project_allocation,
    check_project_budget_integrity,
    check_project_take_on_integrity,
    check_retention_release_integrity,
    check_wip_integrity,
    check_project_finance_sod,
)
