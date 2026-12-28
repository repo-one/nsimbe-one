"""Entry point for sub-ledger documents (AP, AR) to post a journal through the Day 2 engine.

`post_subledger_journal` takes the lines a document has already worked out (a supplier invoice,
a payment, a customer invoice, a receipt), validates them with `validate_journal()` (every Day 2
rule: balance, per-line conversion, control-account counterparties, open period) and, only if
everything passes, writes the journal and walks it through the real states

    draft -> pending_approval -> approved -> posted

inside the CALLER'S transaction. Nothing is committed here (see the contract at the top of
`service.py`). A failure raises `JournalError` BEFORE anything is written, so nothing is saved
and the caller's document keeps its state:

    422 journal_invalid   `reasons` lists every validation failure (and `imbalance_minor`)
    422 <structural>      invalid_source, invalid_source_reference, invalid_amount, invalid_rate,
                          unknown_account, unknown_project, unknown_currency, ... (as the engine)
    403 segregation_of_duties   approver missing or the same user as the preparer
    409 period_not_open   the GL date falls in a closed or future period

Numbering: series `AP` for `ap_*` sources, `AR` for `ar_*` sources, `BK` for the bank sources
(bank_charges, bank_suspense, suspense_clearance), `FX` for fx_revaluation and fx_conversion
(FX-UK-2026-10-0001) and `IC` for intercompany, gapless per company, series and GL calendar month
(the same `journal_sequences` table as MJ). The opening-balance journal is not posted here: it
goes through the normal journal workflow (engines/ledger/service).

Day 5 (FX and treasury journals, sources fx_revaluation, fx_conversion, intercompany) have a
two-step workflow that does not use the GL manual endpoints:

    propose_subledger_journal(...)            validates fully, writes the journal `pending_approval`
                                              with its preparer, numbered, no ledger entries
    approve_and_post_subledger_journal(...)   approver != preparer, period still open, re-validates,
                                              approves and posts (ledger entries created)
    reject_subledger_journal(...)             approver != preparer, reason; journal `rejected`

`post_subledger_journal` posts fx_conversion and intercompany journals in one step too (preparer,
approver and poster given) but never fx_revaluation, which is always proposed and approved.
Revaluation lines (transaction amount 0 on a FOREIGN-currency line with a functional amount,
CONVENTIONS s.6) pass validation; a functional-currency line with transaction 0 is still refused.

`bank_ref` (Day 4): a line of a bank-source journal may carry the bank transaction ID it was
created from (at most 30 characters); the engine copies it from the journal line to its ledger
entry, and the database ties the two. Other sources refuse it (422 `bank_ref_not_allowed`).

Rounding residue (CONVENTIONS s.6, Day 3 plan "Fixed decisions"): when every line is converted
separately, each transaction currency balances and the functional totals differ only by rounding,
one extra line absorbs the difference. Deviation from the plan's wording, for validity: the
"largest line" is chosen among the FOREIGN-currency lines. A residue line has transaction amount 0,
which is only legal on a foreign-currency line (B2-P1-1); on a functional-currency line it would
fail `zero_amount`. In a journal wholly in one foreign currency the two readings are identical.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.ledger.money import convert_half_up, format_rate
from app.engines.ledger.service import (
    APPROVED,
    DRAFT,
    ENTITY_PREFIXES,
    FX_TREASURY_SOURCES,
    MAX_AMOUNT_MINOR,
    MAX_LINES,
    PENDING,
    JournalError,
    _audit,
    _fail,
    _find_period,
    _fresh_period,
    _lines,
    _load_journal,
    _lookup_references,
    _next_number,
    _post_approved,
    _reject_pending,
    _require_status,
    _run_validation,
    check_counterparty,
)
from app.engines.ledger.validation import (
    AccountInfo,
    JournalLineInput,
    PeriodInfo,
    validate_journal,
)
from app.models import (
    ChartOfAccount,
    Company,
    Currency,
    JournalHeader,
    JournalLine,
    User,
)
from app.models.ledger import COUNTERPARTY_TYPES, JOURNAL_SOURCES, JOURNAL_TYPES

BANK_SOURCES = ("bank_charges", "bank_suspense", "suspense_clearance")
SUBLEDGER_SOURCES = tuple(
    source for source in JOURNAL_SOURCES if source not in ("manual", "opening_balance")
)
SERIES_BY_PREFIX = {"ap_": "AP", "ar_": "AR"}
BANK_SERIES = "BK"
# Day 5: `post_subledger_journal` posts every sub-ledger source except fx_revaluation, which is
# always proposed by the revaluation engine and approved by a second user.
POSTABLE_SOURCES = tuple(source for source in SUBLEDGER_SOURCES if source != "fx_revaluation")
SERIES_BY_SOURCE = {
    "fx_revaluation": "FX",
    "fx_conversion": "FX",
    "intercompany": "IC",
    # Day 7: the payroll run's journals, expense claim and reimbursement journals.
    "payroll": "PY",
    "expense_claim": "EX",
    "expense_reimbursement": "EX",
}
MAX_BANK_REF = 30
RESIDUE_DESCRIPTION = "Rounding residue (CONVENTIONS §6)"
_PERIOD_REASONS = frozenset({"period_closed", "period_future"})


@dataclass
class SubledgerLine:
    """One journal line as a sub-ledger document supplies it.

    `exchange_rate` is functional per 1 transaction unit, text with at most 4 dp. When
    `functional_amount_minor` is None it is `HALF_UP(transaction x rate)`; when given it is
    validated against that conversion like any other line.
    """

    account_code: str
    side: str
    currency_code: str
    transaction_amount_minor: int
    exchange_rate: str
    functional_amount_minor: int | None = None
    description: str | None = None
    project_code: str | None = None
    cost_centre_code: str | None = None
    counterparty_type: str | None = None
    counterparty_code: str | None = None
    reference: str | None = None
    bank_ref: str | None = None


@dataclass
class _Line:
    """A line with its codes resolved to rows and its functional amount known."""

    side: str
    currency_code: str
    transaction_amount_minor: int
    exchange_rate: str
    functional_amount_minor: int
    account: ChartOfAccount
    description: str | None = None
    project_id: int | None = None
    project_company_id: int | None = None
    cost_centre_id: int | None = None
    cost_centre_company_id: int | None = None
    counterparty_type: str | None = None
    counterparty_code: str | None = None
    reference: str | None = None
    project_code: str | None = None
    cost_centre_code: str | None = None
    bank_ref: str | None = None


def _series_for(source: str) -> str:
    if source in SERIES_BY_SOURCE:
        return SERIES_BY_SOURCE[source]
    if source in BANK_SOURCES:
        return BANK_SERIES
    for prefix, series in SERIES_BY_PREFIX.items():
        if source.startswith(prefix):
            return series
    raise _fail("invalid_source", f"Source {source!r} has no journal series.", 422)


def _check_header(
    session: Session,
    *,
    allowed: tuple[str, ...] = POSTABLE_SOURCES,
    proposal: bool = False,
    **header,
) -> Company:
    """Validate the journal header. A proposal has a preparer only (no approver or poster yet)."""
    source = header["source"]
    if source not in allowed:
        raise _fail(
            "invalid_source",
            f"Source {source!r} is not accepted here; use one of {', '.join(allowed)}.",
            422,
        )
    reference = header["source_reference"]
    if not isinstance(reference, str) or not reference.strip() or len(reference) > 50:
        raise _fail("invalid_source_reference", "Source reference must be 1 to 50 characters.", 422)
    company = session.get(Company, header["company_id"])
    if company is None:
        raise _fail("not_found", "Company not found.", 404)
    if company.code not in ENTITY_PREFIXES:
        raise _fail("journal_series_missing", f"No journal prefix for {company.code}.", 500)
    if header["journal_type"] not in JOURNAL_TYPES or header["journal_type"] == "reversal":
        raise _fail(
            "invalid_journal_type",
            f"Journal type {header['journal_type']!r} is not allowed.",
            422,
        )
    description = header["description"]
    if not description or not description.strip() or len(description) > 500:
        raise _fail("invalid_description", "Description must be 1 to 500 characters.", 422)
    approver, preparer = header["approved_by_user_id"], header["prepared_by_user_id"]
    if not proposal and (approver is None or approver == preparer):
        raise _fail(
            "segregation_of_duties",
            "The approver must be a different user from the preparer.",
            403,
        )
    for user_id in {preparer} if proposal else {preparer, approver, header["posted_by_user_id"]}:
        if (
            isinstance(user_id, bool)
            or not isinstance(user_id, int)
            or session.get(User, user_id) is None
        ):
            raise _fail("unknown_user", f"User {user_id!r} does not exist.", 422)
    return company


def _resolve_lines(
    session: Session, company: Company, lines: list[SubledgerLine], source: str
) -> list[_Line]:
    if not 1 <= len(lines) <= MAX_LINES:
        raise _fail("invalid_lines", f"A journal takes 1 to {MAX_LINES} lines.", 422)
    known_currencies = set(session.scalars(select(Currency.code)))
    resolved: list[_Line] = []
    for number, line in enumerate(lines, start=1):
        label = f"Line {number}"
        if line.side not in ("Dr", "Cr"):
            raise _fail("invalid_side", f"{label}: side must be Dr or Cr.", 422, line=number)
        amount = line.transaction_amount_minor
        # Transaction 0 is legal only for a carrying-amount adjustment: a foreign-currency line
        # with an explicit functional amount > 0 (CONVENTIONS s.6 exemption).
        adjustment = (
            amount == 0
            and not isinstance(amount, bool)
            and line.currency_code != company.functional_currency_code
            and isinstance(line.functional_amount_minor, int)
            and not isinstance(line.functional_amount_minor, bool)
            and line.functional_amount_minor > 0
        )
        if not adjustment and (
            isinstance(amount, bool)
            or not isinstance(amount, int)
            or not 1 <= amount <= MAX_AMOUNT_MINOR
        ):
            raise _fail(
                "invalid_amount",
                f"{label}: amount must be a whole number of minor units, 1 to {MAX_AMOUNT_MINOR}.",
                422,
                line=number,
            )
        if line.currency_code not in known_currencies:
            raise _fail(
                "unknown_currency",
                f"{label}: currency {line.currency_code!r} does not exist.",
                422,
                line=number,
            )
        try:
            rate = format_rate(line.exchange_rate)
        except (TypeError, ValueError) as error:
            raise _fail(
                "invalid_rate", f"{label}: exchange rate is not valid: {error}.", 422, line=number
            ) from error
        functional = line.functional_amount_minor
        if functional is None:
            functional = convert_half_up(amount, rate)
        elif (
            isinstance(functional, bool)
            or not isinstance(functional, int)
            or not 0 <= functional <= MAX_AMOUNT_MINOR
        ):
            raise _fail(
                "invalid_amount",
                f"{label}: functional amount must be a whole number of minor units.",
                422,
                line=number,
            )
        if line.counterparty_type not in (None, *COUNTERPARTY_TYPES):
            raise _fail(
                "invalid_counterparty_type",
                f"{label}: counterparty type must be customer, supplier, contractor or employee.",
                422,
                line=number,
            )
        for text_value, name, limit in (
            (line.description, "description", 200),
            (line.reference, "reference", 50),
            (line.counterparty_code, "counterparty code", 30),
        ):
            if text_value is not None and len(text_value) > limit:
                raise _fail(
                    "invalid_text",
                    f"{label}: {name} must be at most {limit} characters.",
                    422,
                    line=number,
                )
        if line.bank_ref is not None:
            if source not in BANK_SOURCES:
                raise _fail(
                    "bank_ref_not_allowed",
                    f"{label}: bank_ref is only carried by bank journals, not {source}.",
                    422,
                    line=number,
                )
            if (
                not isinstance(line.bank_ref, str)
                or not line.bank_ref.strip()
                or len(line.bank_ref) > MAX_BANK_REF
            ):
                raise _fail(
                    "invalid_bank_ref",
                    f"{label}: bank_ref must be 1 to {MAX_BANK_REF} characters.",
                    422,
                    line=number,
                )
        check_counterparty(
            session, company.id, number, line.counterparty_type, line.counterparty_code
        )
        account, project, cost_centre = _lookup_references(session, company, line, number)
        resolved.append(
            _Line(
                side=line.side,
                currency_code=line.currency_code,
                transaction_amount_minor=amount,
                exchange_rate=rate,
                functional_amount_minor=functional,
                account=account,
                description=line.description,
                project_id=project.id if project else None,
                project_company_id=project.company_id if project else None,
                cost_centre_id=cost_centre.id if cost_centre else None,
                cost_centre_company_id=cost_centre.company_id if cost_centre else None,
                counterparty_type=line.counterparty_type,
                counterparty_code=line.counterparty_code,
                reference=line.reference,
                project_code=line.project_code,
                cost_centre_code=line.cost_centre_code,
                bank_ref=line.bank_ref,
            )
        )
    return resolved


def _residue_line(lines: list[_Line], functional_currency: str) -> _Line | None:
    """The rounding-residue line for separately converted lines, or None when none is due."""
    debit = sum(line.functional_amount_minor for line in lines if line.side == "Dr")
    credit = sum(line.functional_amount_minor for line in lines if line.side == "Cr")
    if debit == credit:
        return None
    for currency in {line.currency_code for line in lines}:
        in_currency = [line for line in lines if line.currency_code == currency]
        if sum(line.transaction_amount_minor for line in in_currency if line.side == "Dr") != sum(
            line.transaction_amount_minor for line in in_currency if line.side == "Cr"
        ):
            return None  # not a rounding difference: the document itself does not balance
    foreign = [line for line in lines if line.currency_code != functional_currency]
    residue = abs(debit - credit)
    if not foreign or 2 * residue > len(foreign):
        return None  # rounding of n lines cannot exceed n/2 minor units: this is a real error
    largest = max(enumerate(foreign), key=lambda item: (item[1].functional_amount_minor, -item[0]))[
        1
    ]
    return _Line(
        side="Cr" if debit > credit else "Dr",
        currency_code=largest.currency_code,
        transaction_amount_minor=0,
        exchange_rate=largest.exchange_rate,
        functional_amount_minor=residue,
        account=largest.account,
        description=RESIDUE_DESCRIPTION,
        project_id=largest.project_id,
        project_company_id=largest.project_company_id,
        cost_centre_id=largest.cost_centre_id,
        cost_centre_company_id=largest.cost_centre_company_id,
        counterparty_type=largest.counterparty_type,
        counterparty_code=largest.counterparty_code,
    )


def _validated_lines(
    session: Session,
    company: Company,
    period,
    gl_date: date,
    lines: list[SubledgerLine],
    source: str,
):
    """Resolve the lines (plus a rounding-residue line when due) and validate the journal."""
    resolved = _resolve_lines(session, company, lines, source)
    residue = _residue_line(resolved, company.functional_currency_code)
    if residue is not None:
        resolved.append(residue)

    result = validate_journal(
        company_id=company.id,
        functional_currency=company.functional_currency_code,
        gl_date=gl_date,
        period=PeriodInfo(period.name, period.status),
        lines=[
            JournalLineInput(
                line_number=number,
                account_code=line.account.code,
                side=line.side,
                currency_code=line.currency_code,
                transaction_amount_minor=line.transaction_amount_minor,
                exchange_rate=line.exchange_rate,
                functional_amount_minor=line.functional_amount_minor,
                counterparty_type=line.counterparty_type,
                counterparty_code=line.counterparty_code,
                project_company_id=line.project_company_id,
                cost_centre_company_id=line.cost_centre_company_id,
            )
            for number, line in enumerate(resolved, start=1)
        ],
        accounts={
            line.account.code: AccountInfo(
                line.account.code, line.account.is_active, line.account.control_type
            )
            for line in resolved
        },
    )
    if not result.ok:
        reasons = [reason.as_dict() for reason in result.reasons]
        period_failure = any(reason.code in _PERIOD_REASONS for reason in result.reasons)
        first = result.reasons[0].message
        more = f" (and {len(reasons) - 1} more)" if len(reasons) > 1 else ""
        raise JournalError(
            "period_not_open" if period_failure else "journal_invalid",
            (
                f"Period {period.name} is {period.status}: "
                if period_failure
                else "Journal invalid: "
            )
            + first
            + more,
            409 if period_failure else 422,
            {"reasons": reasons, "imbalance_minor": result.imbalance_minor},
        )
    return resolved, result


def _write_pending_journal(
    session: Session,
    company: Company,
    period,
    resolved: list[_Line],
    result,
    *,
    source: str,
    source_reference: str,
    journal_type: str,
    gl_date: date,
    description: str,
    prepared_by_user_id: int,
) -> JournalHeader:
    """Write the journal and its lines as a draft, then number it and make it pending_approval."""
    now = utc_now()
    journal = JournalHeader(
        company_id=company.id,
        source=source,
        source_reference=source_reference,
        journal_type=journal_type,
        gl_date=gl_date,
        period_id=period.id,
        description=description.strip(),
        currency_code=company.functional_currency_code,
        status=DRAFT,
        total_debit_minor=result.total_debit_minor,
        total_credit_minor=result.total_credit_minor,
        prepared_by_user_id=prepared_by_user_id,
        prepared_at=now,
    )
    session.add(journal)
    session.flush()
    for number, line in enumerate(resolved, start=1):
        session.add(
            JournalLine(
                journal_id=journal.id,
                line_number=number,
                account_id=line.account.id,
                side=line.side,
                currency_code=line.currency_code,
                transaction_amount_minor=line.transaction_amount_minor,
                exchange_rate=line.exchange_rate,
                functional_amount_minor=line.functional_amount_minor,
                description=line.description,
                project_id=line.project_id,
                cost_centre_id=line.cost_centre_id,
                counterparty_type=line.counterparty_type,
                counterparty_code=line.counterparty_code,
                reference=line.reference,
                bank_ref=line.bank_ref,
            )
        )
    session.flush()
    _audit(
        session,
        prepared_by_user_id,
        journal,
        "journal.created",
        line_count=len(resolved),
        source=source,
        source_reference=source_reference,
    )
    journal.journal_number = _next_number(session, company, gl_date, _series_for(source))
    journal.submitted_at = utc_now()
    journal.status = PENDING
    session.flush()
    return journal


def post_subledger_journal(
    session: Session,
    *,
    company_id: int,
    source: str,
    source_reference: str,
    gl_date: date,
    description: str,
    lines: list[SubledgerLine],
    prepared_by_user_id: int,
    approved_by_user_id: int | None,
    posted_by_user_id: int,
    journal_type: str = "standard",
) -> JournalHeader:
    """Validate, number and post a sub-ledger journal. See the module docstring."""
    company = _check_header(
        session,
        company_id=company_id,
        source=source,
        source_reference=source_reference,
        journal_type=journal_type,
        description=description,
        prepared_by_user_id=prepared_by_user_id,
        approved_by_user_id=approved_by_user_id,
        posted_by_user_id=posted_by_user_id,
    )
    period = _find_period(session, company.id, gl_date)
    if period is None:
        raise _fail("period_not_found", f"No financial period exists for GL date {gl_date}.", 422)

    resolved, result = _validated_lines(session, company, period, gl_date, lines, source)

    # Everything is valid: write the journal and walk it through the real states.
    journal = _write_pending_journal(
        session,
        company,
        period,
        resolved,
        result,
        source=source,
        source_reference=source_reference,
        journal_type=journal_type,
        gl_date=gl_date,
        description=description,
        prepared_by_user_id=prepared_by_user_id,
    )
    origin = {"source": source, "source_reference": source_reference}
    journal.status = APPROVED
    journal.approved_by_user_id = approved_by_user_id
    journal.approved_at = utc_now()
    _audit(session, approved_by_user_id, journal, "journal.approved", **origin)
    session.flush()

    return _post_approved(session, posted_by_user_id, journal, **origin)


def propose_subledger_journal(
    session: Session,
    *,
    company_id: int,
    source: str,
    source_reference: str,
    gl_date: date,
    description: str,
    lines: list[SubledgerLine],
    prepared_by_user_id: int,
    journal_type: str = "standard",
) -> JournalHeader:
    """Validate fully and write an FX / treasury journal as `pending_approval` (Day 5).

    `source` is fx_revaluation, fx_conversion or intercompany (422 invalid_source otherwise). The
    journal is numbered (series FX or IC) and carries its preparer; it has no ledger entries until
    `approve_and_post_subledger_journal`. Same validation and errors as `post_subledger_journal`
    (journal_invalid 422, period_not_open 409, ...); nothing is saved on failure.
    """
    company = _check_header(
        session,
        allowed=FX_TREASURY_SOURCES,
        proposal=True,
        company_id=company_id,
        source=source,
        source_reference=source_reference,
        journal_type=journal_type,
        description=description,
        prepared_by_user_id=prepared_by_user_id,
        approved_by_user_id=None,
        posted_by_user_id=None,
    )
    period = _find_period(session, company.id, gl_date)
    if period is None:
        raise _fail("period_not_found", f"No financial period exists for GL date {gl_date}.", 422)
    resolved, result = _validated_lines(session, company, period, gl_date, lines, source)
    return _write_pending_journal(
        session,
        company,
        period,
        resolved,
        result,
        source=source,
        source_reference=source_reference,
        journal_type=journal_type,
        gl_date=gl_date,
        description=description,
        prepared_by_user_id=prepared_by_user_id,
    )


def _load_fx_treasury_journal(session: Session, journal_id: int) -> JournalHeader:
    journal = _load_journal(session, journal_id)
    if journal.source not in FX_TREASURY_SOURCES:
        raise _fail(
            "invalid_source",
            f"Journal {journal.journal_number} has source {journal.source}; only "
            f"{', '.join(FX_TREASURY_SOURCES)} journals use this workflow.",
            422,
        )
    return journal


def _require_user(session: Session, user_id: object) -> None:
    if (
        isinstance(user_id, bool)
        or not isinstance(user_id, int)
        or session.get(User, user_id) is None
    ):
        raise _fail("unknown_user", f"User {user_id!r} does not exist.", 422)


def approve_and_post_subledger_journal(
    session: Session, journal_id: int, approver_user_id: int
) -> JournalHeader:
    """pending_approval -> approved -> posted for an FX / treasury journal, in one step.

    403 segregation_of_duties when the approver is the preparer, 409 invalid_status unless the
    journal is pending, 409 period_not_open when the period is no longer open, 422 journal_invalid
    when re-validation fails (the journal then stays pending; the caller rolls back). The ledger
    entries are created in the caller's transaction.
    """
    journal = _load_fx_treasury_journal(session, journal_id)
    _require_status(journal, PENDING)
    _require_user(session, approver_user_id)
    if approver_user_id == journal.prepared_by_user_id:
        raise _fail(
            "segregation_of_duties",
            "The approver must be a different user from the preparer.",
            403,
        )
    period = _fresh_period(session, journal.period_id)
    if period.status != "open":
        raise _fail(
            "period_not_open",
            f"Period {period.name} is {period.status}; the journal cannot be approved.",
            409,
            period_status=period.status,
        )
    company = session.get(Company, journal.company_id)
    result = _run_validation(
        session,
        company=company,
        gl_date=journal.gl_date,
        period=period,
        lines=_lines(session, journal.id),
        source=journal.source,
        journal_id=journal.id,
    )
    if not result.ok:
        reasons = [reason.as_dict() for reason in result.reasons]
        more = f" (and {len(reasons) - 1} more)" if len(reasons) > 1 else ""
        raise JournalError(
            "journal_invalid",
            f"Journal invalid: {result.reasons[0].message}{more}",
            422,
            {"reasons": reasons, "imbalance_minor": result.imbalance_minor},
        )
    origin = {"source": journal.source, "source_reference": journal.source_reference}
    journal.status = APPROVED
    journal.approved_by_user_id = approver_user_id
    journal.approved_at = utc_now()
    _audit(session, approver_user_id, journal, "journal.approved", **origin)
    session.flush()
    return _post_approved(session, approver_user_id, journal, **origin)


def reject_subledger_journal(
    session: Session, journal_id: int, user_id: int, reason: str
) -> JournalHeader:
    """pending_approval -> rejected for an FX / treasury journal.

    403 segregation_of_duties for the preparer, 409 invalid_status unless pending, 422
    invalid_reason unless the reason has 3 to 500 characters.
    """
    journal = _load_fx_treasury_journal(session, journal_id)
    _require_user(session, user_id)
    return _reject_pending(session, user_id, journal, reason)
