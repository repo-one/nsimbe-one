"""Fixtures and helpers for the Day 4 banking engine tests (no tests in this module).

Builds on `ap_world` (migrated temp database with reference data, chart, projects, the bar's
parties, the demo actors and the bar's EURGBP rates) and adds:

- `alison.crowther` (FD) and the Harbour / Kestrel / Northgate / Apex parties of scenario D's
  ledger lines (codes read from the H journals' dimensions);
- `ensure_bank_account`: bank account BA-UK-GBP-01 on GL 1010 for MCUK with the bar rules and the
  standard CSV mapping (idempotent; the seed adds the same later);
- `post_scenario_d_ledger`: the ledger side of scenario D exactly as the plan's table says
  (opening balances from H, A-J2 / B-J2 / C-J2 through the Day 3 engines, L1 L2 L3 L8 L9 and the
  G-J2 stand-in as manual journals);
- `bar_statement_rows` / `bar_csv_text`: the statement of scenario D built from the YAML.

Every bar figure, date, reference and label is read from the frozen YAML at run time. Test modules
re-export the fixtures:

    world_template = gl_world.world_template
    ap_template = ap_world.ap_template
    bank_template = bank_world.bank_template
    bank = bank_world.bank
"""

import re
import shutil
from datetime import date
from pathlib import Path

import ap_world
import gl_world
import pytest
from ap_world import scenario
from approval_world import grant_roles
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database.session import create_db_engine
from app.engines import ap as ap_engine
from app.engines.ar import (
    approve_customer_invoice,
    approve_receipt,
    create_customer_invoice_draft,
    create_receipt_draft,
    submit_customer_invoice,
    submit_receipt,
)
from app.engines.banking import accounts, matching, sessions, statements
from app.engines.ledger import service
from app.engines.ledger.service import JournalInput, LineInput
from app.models import (
    BankAccount,
    ChartOfAccount,
    Company,
    Customer,
    Department,
    ExchangeRate,
    JournalHeader,
    LedgerEntry,
    StatementImportMapping,
    Supplier,
    User,
)

BAR = gl_world.BAR
BANK_CODE = "BA-UK-GBP-01"
MAPPING_NAME = "Standard CSV (Transaction ID, Date, Reference, Amount)"
CSV_HEADER = "Transaction ID,Date,Reference,Amount"
MONEY = re.compile(r"£([\d,]+\.\d{2})")


# --- template and fixtures -----------------------------------------------------------------


@pytest.fixture(scope="module")
def bank_template(ap_template, tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("bank_world") / "template.sqlite3"
    shutil.copy(ap_template, path)
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        # The AP/AR worlds hold the per-company GL 1010 bank accounts that payment batches and
        # receipts default to (Day 5); the banking tests create their own, so start from none.
        session.execute(text("DELETE FROM reconciliation_rules"))
        session.execute(text("DELETE FROM bank_accounts"))
        mcuk = session.scalars(select(Company).where(Company.code == "MCUK")).one()
        department = session.scalars(select(Department.id)).first()
        session.add(
            User(
                username="alison.crowther",
                email="alison.crowther@marrenby-construction.example",
                full_name="Alison Crowther",
                job_title="Test user",
                home_company_id=mcuk.id,
                department_id=department,
                password_hash="x",
            )
        )
        grant_roles(session)  # Day 9 P4: approver roles for the new users
        session.commit()
    engine.dispose()
    return path


class Bank(ap_world.Ap):
    """The AP world plus the banking helpers. `u('harriet.lowe')` is a user id."""

    @property
    def harriet(self) -> int:
        return self.u("harriet.lowe")

    @property
    def richard(self) -> int:
        return self.u("richard.ashworth")


@pytest.fixture
def bank(bank_template, tmp_path):
    path = Path(shutil.copy(bank_template, tmp_path / "bank.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        yield Bank(
            session=session,
            company_ids={c: i for c, i in session.execute(select(Company.code, Company.id))},
            user_ids=dict(session.execute(select(User.username, User.id)).all()),
        )
    engine.dispose()


# --- bank account, rules, mapping ----------------------------------------------------------


def ensure_bank_account(
    bw: Bank,
    *,
    code: str = BANK_CODE,
    gl_account_code: str = "1010",
    currency_code: str = "GBP",
    company: str = "MCUK",
    purpose: str = "operating",
    rules: dict | None = None,
) -> BankAccount:
    """The bank account (created with the bar rules and the standard mapping if absent)."""
    found = bw.session.scalars(select(BankAccount).where(BankAccount.code == code)).first()
    if found is None:
        found = accounts.create_bank_account(
            bw.session,
            bw.harriet,
            {
                "company_id": bw.company_ids[company],
                "code": code,
                "name": f"Bank account {code}",
                "bank_name": "Synthetic Bank plc (demo)",
                "masked_account_number": "SYN-****0001",
                "currency_code": currency_code,
                "purpose": purpose,
                "gl_account_code": gl_account_code,
                "rules": rules or {},
            },
        )
    if not bw.session.scalars(
        select(StatementImportMapping.id).where(
            StatementImportMapping.bank_account_id == found.id,
            StatementImportMapping.name == MAPPING_NAME,
        )
    ).first():
        accounts.create_mapping(bw.session, bw.harriet, found.id, standard_mapping())
    return found


def standard_mapping(**overrides) -> dict:
    mapping = {
        "name": MAPPING_NAME,
        "has_header": True,
        "delimiter": ",",
        "date_format": "YYYY-MM-DD",
        "col_bank_txn_id": "Transaction ID",
        "col_date": "Date",
        "col_reference": "Reference",
        "col_amount": "Amount",
    }
    mapping.update(overrides)
    return mapping


def standard_mapping_row(bw: Bank, bank_account: BankAccount) -> StatementImportMapping:
    return bw.session.scalars(
        select(StatementImportMapping).where(
            StatementImportMapping.bank_account_id == bank_account.id,
            StatementImportMapping.name == MAPPING_NAME,
        )
    ).one()


# --- scenario D data from the YAML ---------------------------------------------------------


def scenario_d() -> dict:
    return scenario("D")


def amount_text(minor: int) -> str:
    """Minor units to a decimal string without float: -1845000 -> '-18450.00'."""
    sign = "-" if minor < 0 else ""
    return f"{sign}{abs(minor) // 100}.{abs(minor) % 100:02d}"


def bar_statement_rows() -> list[dict]:
    return scenario_d()["inputs"]["statement"]["rows"]


def bar_csv_text(rows: list[dict] | None = None) -> str:
    """The bar statement as CSV text: header `Transaction ID,Date,Reference,Amount`."""
    lines = [CSV_HEADER]
    for row in rows if rows is not None else bar_statement_rows():
        lines.append(
            f"{row['bank_txn_id']},{row['date']},{row['reference']},{amount_text(row['amount_minor'])}"
        )
    return "\n".join(lines) + "\n"


def statement_data(bw: Bank, bank_account: BankAccount, **overrides) -> dict:
    """Import / preview body for the bar statement of scenario D."""
    inputs = scenario_d()["inputs"]
    data = {
        "bank_account_id": bank_account.id,
        "mapping_id": standard_mapping_row(bw, bank_account).id,
        "statement_reference": "MCUK-OCT-2026",
        "period_start": inputs["account"]["statement_period_start"],
        "period_end": inputs["account"]["statement_period_end"],
        "opening_balance": amount_text(inputs["opening_balances"]["bank_statement_balance_minor"]),
        "closing_balance": amount_text(inputs["statement"]["stated_closing_balance_minor"]),
        "file_name": "mcuk-gbp-2026-10.csv",
        "csv_text": bar_csv_text(),
    }
    data.update(overrides)
    return data


def import_bar_statement(bw: Bank, bank_account: BankAccount | None = None):
    bank_account = bank_account or ensure_bank_account(bw)
    return statements.import_bank_statement(
        bw.session, bw.harriet, statement_data(bw, bank_account)
    )


def start_bar_reconciliation(bw: Bank):
    """Ledger side, bank account, statement import and `start_reconciliation`; returns
    (session, match result, labels): `labels` maps L1.. to ledger entry ids, S01.. to bank ids."""
    entries = post_scenario_d_ledger(bw)
    account = ensure_bank_account(bw)
    statement = import_bar_statement(bw, account)
    rec, result = sessions.start_reconciliation(bw.session, bw.harriet, statement.id)
    return rec, result, {**entries, **statement_row_ids(bw, statement)}


def statement_row_ids(bw: Bank, statement) -> dict[str, int]:
    """S01..S11 -> bank_transactions.id, by row number (the YAML lists the rows in order)."""
    from app.models import BankTransaction

    ids = dict(
        bw.session.execute(
            select(BankTransaction.row_number, BankTransaction.id).where(
                BankTransaction.statement_id == statement.id
            )
        ).all()
    )
    return {row["row"]: ids[number] for number, row in enumerate(bar_statement_rows(), start=1)}


# --- the ledger side of scenario D ---------------------------------------------------------


def _journals(letter: str) -> dict[str, dict]:
    return {j["id"]: j for j in scenario(letter)["expected"]["journals"]}


def _h_journals() -> dict[str, dict]:
    return {j["id"]: j for j in scenario("H")["expected"]["journals"]}


def _d_lines() -> dict[str, dict]:
    return {line["id"]: line for line in scenario_d()["inputs"]["ledger_lines"]}


def _minor(text: str) -> int:
    return int(text.replace(",", "").replace(".", ""))


def _party_codes() -> dict[str, tuple[str, str]]:
    """Counterparty name fragment -> (type, code), from the H journals' dimensions."""
    parties = {}
    for journal in _h_journals().values():
        for line in journal["lines"]:
            dims = line["dimensions"]
            for kind in ("customer", "supplier"):
                if kind in dims:
                    parties[journal["description"]] = (kind, dims[kind])
    return parties


def ensure_d_parties(bw: Bank) -> None:
    """The customer and the three suppliers of the opening debtors / creditors (idempotent)."""
    session, mcuk = bw.session, bw.mcuk
    wanted: dict[str, tuple[str, str]] = {}
    for journal_id in ("L1", "L2", "L3", "L8", "L9"):
        journal = _h_journals()[journal_id]
        for line in journal["lines"]:
            for kind in ("customer", "supplier"):
                if kind in line["dimensions"]:
                    wanted[line["dimensions"][kind]] = (kind, journal["description"])
    for code, (kind, _description) in wanted.items():
        model = Customer if kind == "customer" else Supplier
        if session.scalars(select(model.id).where(model.code == code)).first():
            continue
        name = f"{code} (scenario D party)"
        extra = {"supplier_type": "services"} if kind == "supplier" else {}
        session.add(
            model(
                company_id=mcuk,
                code=code,
                name=name,
                country_code="GB",
                currency_code="GBP",
                payment_terms_days=30,
                **extra,
            )
        )
    session.flush()


def _opening_lines(bw: Bank) -> list[LineInput]:
    rows = scenario("H")["inputs"]["opening_trial_balance"]["rows"]
    journals = _h_journals()
    customer = next(
        line["dimensions"]["customer"]
        for line in journals["L1"]["lines"]
        if "customer" in line["dimensions"]
    )
    supplier_by_name = {}
    for journal_id in ("L2", "L3", "L8"):
        journal = journals[journal_id]
        code = next(
            line["dimensions"]["supplier"]
            for line in journal["lines"]
            if "supplier" in line["dimensions"]
        )
        name = re.search(r"Payment to (.+?) \(", journal["description"]).group(1)
        supplier_by_name[name] = code
    lines: list[LineInput] = []
    for row in rows:
        side = "Dr" if row["dr_minor"] else "Cr"
        amount = row["dr_minor"] or row["cr_minor"]
        account, detail = row["account"], row["detail"]
        if account == "1100":
            parts = [
                (ref, _minor(money))
                for ref, money in re.findall(r"(INV-UK-\d+) £([\d,]+\.\d{2})", detail)
            ]
            assert sum(part for _, part in parts) == amount
            lines += [
                LineInput(
                    account,
                    side,
                    part,
                    counterparty_type="customer",
                    counterparty_code=customer,
                    reference=ref,
                )
                for ref, part in parts
            ]
        elif account == "2100":
            parts = [
                (name.strip(), _minor(money))
                for name, money in re.findall(r"([A-Za-z ]+?) £([\d,]+\.\d{2})", detail)
            ]
            assert sum(part for _, part in parts) == amount
            lines += [
                LineInput(
                    account,
                    side,
                    part,
                    counterparty_type="supplier",
                    counterparty_code=supplier_by_name[name],
                )
                for name, part in parts
            ]
        elif account == "1020":
            euros = _minor(re.search(r"€([\d,]+\.\d{2})", detail).group(1))
            rate = re.search(r"closing ([\d.]+)", detail).group(1)
            on = date.fromisoformat(scenario("H")["inputs"]["opening_trial_balance"]["date"])
            if not bw.session.scalar(
                select(ExchangeRate.id).where(
                    ExchangeRate.from_currency == "EUR", ExchangeRate.rate_date == on
                )
            ):
                bw.session.add(
                    ExchangeRate(from_currency="EUR", to_currency="GBP", rate_date=on, rate=rate)
                )
                bw.session.flush()
            lines.append(LineInput(account, side, euros, currency_code="EUR"))
        else:
            lines.append(LineInput(account, side, amount))
    return lines


def post_opening_balances(bw: Bank) -> JournalHeader:
    """H's opening trial balance through the opening-balance workflow: richard.ashworth prepares,
    alison.crowther approves and posts."""
    opening = scenario("H")["inputs"]["opening_trial_balance"]
    ensure_d_parties(bw)
    journal = service.create_draft(
        bw.session,
        bw.richard,
        JournalInput(
            company_id=bw.mcuk,
            journal_type="standard",
            gl_date=date.fromisoformat(opening["date"]),
            description="Opening balances (take-on)",
            reference=f"OPENING-{opening['date']}",
            lines=_opening_lines(bw),
            source="opening_balance",
        ),
    )
    service.submit(bw.session, bw.richard, journal.id)
    service.approve(bw.session, bw.u("alison.crowther"), journal.id)
    service.post(bw.session, bw.u("alison.crowther"), journal.id)
    return journal


def _manual_journal(
    bw: Bank, spec: dict, d_reference: str, description: str | None = None
) -> JournalHeader:
    """A manual journal with the lines of a bar journal spec; prepared by james.holloway, approved
    and posted by richard.ashworth; header reference (and counterparty line reference) = the D
    ledger reference."""
    lines = []
    for line in spec["lines"]:
        dims = line["dimensions"]
        kind = next((k for k in ("customer", "supplier") if k in dims), None)
        lines.append(
            LineInput(
                account_code=line["account"],
                side=line["side"],
                amount_minor=line["txn_amount_minor"],
                counterparty_type=kind,
                counterparty_code=dims[kind] if kind else None,
                reference=d_reference if kind else None,
            )
        )
    james, richard = bw.u("james.holloway"), bw.richard
    journal = service.create_draft(
        bw.session,
        james,
        JournalInput(
            company_id=bw.mcuk,
            journal_type="standard",
            gl_date=date.fromisoformat(spec["gl_date"]),
            description=description or spec["description"],
            reference=d_reference,
            lines=lines,
        ),
    )
    service.submit(bw.session, james, journal.id)
    service.approve(bw.session, richard, journal.id)
    service.post(bw.session, richard, journal.id)
    return journal


def post_scenario_a_payment(bw: Bank) -> JournalHeader:
    """Scenario A through the Day 3 AP engine (PO, GRN, invoice, payment batch); returns A-J2."""
    scen = scenario("A")
    inputs = scen["inputs"]
    session = bw.session
    po_in, inv_in, pay_in = inputs["purchase_order"], inputs["supplier_invoice"], inputs["payment"]
    line_in = po_in["lines"][0]
    hannah, james = bw.u("hannah.doyle"), bw.u("james.holloway")
    po = ap_engine.create_po_draft(
        session,
        hannah,
        {
            "company_id": bw.mcuk,
            "supplier_code": inputs["supplier"]["code"],
            "order_date": date.fromisoformat(po_in["date"]),
            "number": po_in["id"],
            "lines": [
                {
                    "description": line_in["description"],
                    "account_code": "5100",
                    "project_code": inputs["project"]["code"],
                    "quantity_centi": ap_world.centi(line_in["quantity_tonnes"]),
                    "unit": "tonne",
                    "unit_price_minor": line_in["unit_price_minor"],
                }
            ],
        },
    )
    ap_engine.submit_po(session, hannah, po.id)
    ap_engine.approve_po(session, james, po.id)
    grn_in = inputs["goods_received"]
    ap_engine.record_goods_receipt(
        session,
        bw.u("michael.brennan"),
        po.id,
        date.fromisoformat(grn_in["date"]),
        [{"line_number": 1, "quantity_received_centi": ap_world.centi(grn_in["quantity_tonnes"])}],
        number=grn_in["id"],
    )
    (po_line_id,) = ap_world.po_line_ids(bw, po)
    invoice = ap_engine.create_invoice_draft(
        session,
        bw.u("sophie.hartley"),
        {
            "company_id": bw.mcuk,
            "invoice_type": "standard",
            "counterparty_code": inputs["supplier"]["code"],
            "supplier_invoice_number": inv_in["id"],
            "invoice_date": date.fromisoformat(inv_in["date"]),
            "purchase_order_id": po.id,
            "lines": [
                {
                    "account_code": "5100",
                    "description": line_in["description"],
                    "project_code": inputs["project"]["code"],
                    "purchase_order_line_id": po_line_id,
                    "quantity_centi": ap_world.centi(inv_in["quantity_tonnes"]),
                    "unit_price_minor": inv_in["unit_price_minor"],
                }
            ],
        },
    )
    ap_engine.match_purchase_order(session, invoice)
    ap_engine.submit_invoice(session, bw.u("sophie.hartley"), invoice.id)
    ap_engine.approve_invoice(session, james, invoice.id)
    batch = ap_world.full_batch(
        bw,
        date.fromisoformat(pay_in["date"]),
        [
            {
                "counterparty_code": inputs["supplier"]["code"],
                "payment_number": pay_in["id"],
                "invoice_ids": [invoice.id],
            }
        ],
    )
    ap_engine.release_payment_batch(session, bw.u("harriet.lowe"), batch.id)
    from app.models import SupplierPayment

    payment = session.scalars(
        select(SupplierPayment).where(SupplierPayment.payment_number == pay_in["id"])
    ).one()
    return session.get(JournalHeader, payment.journal_id)


def post_scenario_b_payment(bw: Bank) -> JournalHeader:
    """Scenario B's contractor self-bill and payment through the AP engine; returns B-J2."""
    inputs = scenario("B")["inputs"]
    session = bw.session
    timesheet = ap_world.make_contractor_timesheet(bw)
    doc = inputs["payable_document"]
    invoice = ap_engine.create_invoice_draft(
        session,
        bw.u("sophie.hartley"),
        {
            "company_id": bw.mcuk,
            "invoice_type": "self_billed",
            "counterparty_code": inputs["contractor"]["code"],
            "supplier_invoice_number": doc["id"],
            "invoice_date": date.fromisoformat(doc["date"]),
            "timesheet_id": timesheet.id,
            "lines": [
                {
                    "account_code": "5200",
                    "description": "Approved hours",
                    "project_code": "LCT",
                    "quantity_centi": timesheet.hours_approved_centi,
                    "unit_price_minor": inputs["rate"]["hourly_rate_minor"],
                }
            ],
        },
    )
    ap_engine.submit_invoice(session, bw.u("sophie.hartley"), invoice.id)
    ap_engine.approve_invoice(session, bw.u("james.holloway"), invoice.id)
    pay = inputs["payment"]
    batch = ap_world.full_batch(
        bw,
        date.fromisoformat(pay["date"]),
        [
            {
                "counterparty_code": inputs["contractor"]["code"],
                "payment_number": pay["id"],
                "invoice_ids": [invoice.id],
            }
        ],
    )
    ap_engine.release_payment_batch(session, bw.u("harriet.lowe"), batch.id)
    from app.models import SupplierPayment

    payment = session.scalars(
        select(SupplierPayment).where(SupplierPayment.payment_number == pay["id"])
    ).one()
    return session.get(JournalHeader, payment.journal_id)


def post_scenario_c_receipt(bw: Bank) -> JournalHeader:
    """Scenario C's invoice and receipt through the AR engine; returns C-J2."""
    inputs = scenario("C")["inputs"]
    session = bw.session
    preparer, approver = bw.u("emma.whitfield"), bw.u("james.holloway")
    invoice = create_customer_invoice_draft(
        session,
        preparer,
        {
            "company_id": bw.mcuk,
            "customer_code": inputs["customer"]["code"],
            "invoice_date": inputs["invoice"]["gl_date"],
            "project_code": inputs["project"]["code"],
            "contract_reference": inputs["project"]["contract"],
            "description": inputs["invoice"]["description"],
            "retention_rate": inputs["retention"]["rate_pct"],
            "number": inputs["invoice"]["id"],
            "lines": [
                {
                    "description": inputs["invoice"]["description"],
                    "project_code": inputs["project"]["code"],
                    "amount_minor": inputs["invoice"]["gross_value_minor"],
                }
            ],
        },
    )
    submit_customer_invoice(session, preparer, invoice.id)
    approve_customer_invoice(session, approver, invoice.id)
    receipt = create_receipt_draft(
        session,
        preparer,
        {
            "company_id": bw.mcuk,
            "customer_code": inputs["customer"]["code"],
            "receipt_date": inputs["receipt"]["date"],
            "amount_minor": inputs["receipt"]["amount_minor"],
            "currency_code": "GBP",
            "payer_reference": inputs["receipt"]["customer_reference"],
            "allocations": [
                {"invoice_id": invoice.id, "amount_minor": inputs["receipt"]["amount_minor"]}
            ],
        },
    )
    submit_receipt(session, preparer, receipt.id)
    approve_receipt(session, bw.richard, receipt.id)
    return session.get(JournalHeader, receipt.journal_id)


def post_scenario_d_ledger(bw: Bank) -> dict[str, int]:
    """Post the ledger side of scenario D (see the plan's table) and return {'L1': entry id, ...}.

    Idempotent per world: a second call returns the labels without posting again."""
    if not getattr(bw, "_d_ledger", None):
        ensure_bank_account(bw)  # payments and receipts settle into the 1010 bank account
        post_opening_balances(bw)
        post_scenario_a_payment(bw)
        post_scenario_b_payment(bw)
        post_scenario_c_receipt(bw)
        d_lines = _d_lines()
        h_journals = _h_journals()
        for label in ("L1", "L2", "L3", "L8", "L9"):
            _manual_journal(bw, h_journals[label], d_lines[label]["reference"])
        g_j2 = next(j for j in scenario("G")["expected"]["journals"] if j["id"] == "G-J2")
        _manual_journal(
            bw,
            g_j2,
            d_lines["L5"]["reference"],
            description=(
                "October net pay (scenario G G-J2) — manual stand-in until payroll (Day 7)"
            ),
        )
        bw.session.flush()
        bw._d_ledger = ledger_labels(bw)
    return bw._d_ledger


def ledger_labels(bw: Bank) -> dict[str, int]:
    """L1..L9 -> ledger entry id on 1010 by (reference, date, signed amount), from the YAML."""
    account = bw.session.scalars(select(ChartOfAccount).where(ChartOfAccount.code == "1010")).one()
    entries = bw.session.execute(
        select(LedgerEntry, JournalHeader)
        .join(JournalHeader, JournalHeader.id == LedgerEntry.journal_id)
        .where(LedgerEntry.account_id == account.id, LedgerEntry.company_id == bw.mcuk)
    ).all()
    views = matching._views(bw.session, [(e, h) for e, h in entries])
    labels = {}
    for line in scenario_d()["inputs"]["ledger_lines"]:
        reference = matching.normalise_reference(line["reference"])
        found = [
            v
            for v in views
            if v.gl_date == date.fromisoformat(line["date"])
            and v.signed_amount_minor == line["amount_minor"]
            and reference in v.match_keys
            and v.source != "opening_balance"
        ]
        assert len(found) == 1, f"{line['id']}: {len(found)} ledger lines found"
        labels[line["id"]] = found[0].entry_id
    return labels


# --- a world with the bar reconciliation already started -----------------------------------


def _make_bank(session: Session) -> Bank:
    return Bank(
        session=session,
        company_ids={c: i for c, i in session.execute(select(Company.code, Company.id))},
        user_ids=dict(session.execute(select(User.username, User.id)).all()),
    )


@pytest.fixture(scope="module")
def recon_template(bank_template, tmp_path_factory) -> Path:
    """The bar ledger side, bank account, statement and started reconciliation, committed."""
    path = tmp_path_factory.mktemp("recon_world") / "template.sqlite3"
    shutil.copy(bank_template, path)
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        start_bar_reconciliation(_make_bank(session))
        session.commit()
    engine.dispose()
    return path


@pytest.fixture
def recon(recon_template, tmp_path):
    """A `Bank` world with `.rec` (the started session) and `.labels` (L1..L9, S01..S11 -> ids)."""
    from app.models import BankStatement, ReconciliationSession

    path = Path(shutil.copy(recon_template, tmp_path / "recon.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        bw = _make_bank(session)
        bw.rec = session.scalars(select(ReconciliationSession)).one()
        statement = session.get(BankStatement, bw.rec.statement_id)
        bw.labels = {**ledger_labels(bw), **statement_row_ids(bw, statement)}
        yield bw
    engine.dispose()
