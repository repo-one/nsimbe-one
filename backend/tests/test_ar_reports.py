"""Day 3 P3: debtor ageing (bucket boundaries), outstanding balances and customer statements."""

from datetime import date, timedelta

import ar_world
import pytest
from sqlalchemy import select

from app.engines.ar import (
    ageing_bucket,
    approve_customer_invoice,
    approve_receipt,
    calculate_debtor_ageing,
    calculate_outstanding_balance,
    create_customer_invoice_draft,
    create_receipt_draft,
    generate_customer_statement,
    submit_customer_invoice,
    submit_receipt,
)
from app.engines.errors import DocumentError
from app.models import Customer

aw = ar_world.aw
world = ar_world.world
world_template = ar_world.world_template

PREP, APPR = "emma.whitfield", "james.holloway"
DUE = date(2026, 10, 10)


def _invoice(aw, amount, invoice_date="2026-10-01", due="2026-10-10", **more):
    invoice = create_customer_invoice_draft(
        aw.session,
        aw.uid(PREP),
        {
            "company_id": aw.mcuk,
            "customer_code": "CUS-UK-TEST",
            "invoice_date": invoice_date,
            "due_date": due,
            "lines": [{"description": "Works", "project_code": "TIU", "amount_minor": amount}],
            **more,
        },
    )
    submit_customer_invoice(aw.session, aw.uid(PREP), invoice.id)
    approve_customer_invoice(aw.session, aw.uid(APPR), invoice.id)
    aw.session.commit()
    return invoice


def _receipt(aw, invoice, amount, on):
    receipt = create_receipt_draft(
        aw.session,
        aw.uid(PREP),
        {
            "company_id": aw.mcuk,
            "customer_code": "CUS-UK-TEST",
            "receipt_date": on,
            "amount_minor": amount,
            "currency_code": "GBP",
            "payer_reference": "REF",
            "allocations": [{"invoice_id": invoice.id, "amount_minor": amount}],
        },
    )
    submit_receipt(aw.session, aw.uid(PREP), receipt.id)
    approve_receipt(aw.session, aw.uid("richard.ashworth"), receipt.id)
    aw.session.commit()
    return receipt


@pytest.mark.parametrize(
    ("days", "bucket"),
    [
        (-5, "not_due"),
        (0, "not_due"),
        (1, "1_30"),
        (30, "1_30"),
        (31, "31_60"),
        (60, "31_60"),
        (61, "61_90"),
        (90, "61_90"),
        (91, "over_90"),
    ],
)
def test_ageing_bucket_boundaries(aw, days, bucket):
    assert ageing_bucket(days) == bucket
    invoice = _invoice(aw, 10_000)
    ageing = calculate_debtor_ageing(aw.session, aw.mcuk, DUE + timedelta(days=days))
    (customer,) = ageing.customers
    (row,) = customer.rows
    assert (row.invoice_id, row.days_past_due, row.bucket) == (invoice.id, days, bucket)
    assert ageing.bucket_totals_functional_minor[bucket] == 10_000
    assert ageing.outstanding_functional_minor == 10_000
    assert customer.bucket_totals_minor[bucket] == 10_000


def test_ageing_is_as_at_a_date_and_excludes_retention_and_later_documents(aw):
    first = _invoice(aw, 100_000, retention_rate="10", project_code="TIU")  # due 10 Oct
    _invoice(aw, 50_000, invoice_date="2026-10-20", due="2026-11-30")
    _receipt(aw, first, 30_000, "2026-10-25")
    ageing = calculate_debtor_ageing(aw.session, aw.mcuk, date(2026, 10, 31))
    (customer,) = ageing.customers
    by_number = {row.invoice_number: row for row in customer.rows}
    row = by_number[first.invoice_number]
    assert row.outstanding_minor == 90_000 - 30_000
    assert (row.bucket, row.days_past_due) == ("1_30", 21)
    assert sum(r.outstanding_minor for r in customer.rows) == 60_000 + 50_000
    assert ageing.bucket_totals_functional_minor["not_due"] == 50_000
    assert customer.retention_held_minor == ageing.retention_held_functional_minor == 10_000
    assert ageing.outstanding_functional_minor == 110_000  # retention is not aged
    earlier = calculate_debtor_ageing(aw.session, aw.mcuk, date(2026, 10, 24))
    assert earlier.outstanding_functional_minor == 140_000
    empty = calculate_debtor_ageing(aw.session, aw.mcuk, date(2026, 9, 30))
    assert empty.customers == [] and empty.outstanding_functional_minor == 0


def test_unapproved_invoices_and_unknown_company(aw):
    create_customer_invoice_draft(
        aw.session,
        aw.uid(PREP),
        {
            "company_id": aw.mcuk,
            "customer_code": "CUS-UK-TEST",
            "invoice_date": "2026-10-01",
            "lines": [{"description": "x", "project_code": "TIU", "amount_minor": 5}],
        },
    )
    assert calculate_debtor_ageing(aw.session, aw.mcuk, date(2026, 11, 30)).customers == []
    with pytest.raises(DocumentError) as info:
        calculate_debtor_ageing(aw.session, 9999, date(2026, 11, 30))
    assert info.value.http_status == 404


def test_outstanding_balance_as_at_dates(aw):
    invoice = _invoice(aw, 100_000, retention_rate="5", project_code="TIU")
    _receipt(aw, invoice, 40_000, "2026-10-20")
    now = calculate_outstanding_balance(aw.session, invoice.id)
    assert (now.amount_due_minor, now.received_minor, now.outstanding_minor) == (
        95_000,
        40_000,
        55_000,
    )
    assert now.retention_held_minor == 5_000 and now.outstanding_carrying_minor == 55_000
    before = calculate_outstanding_balance(aw.session, invoice.id, date(2026, 10, 19))
    assert (before.received_minor, before.outstanding_minor) == (0, 95_000)
    not_yet = calculate_outstanding_balance(aw.session, invoice.id, date(2026, 9, 30))
    assert not_yet.outstanding_minor == 0 and not_yet.retention_held_minor == 0
    with pytest.raises(DocumentError):
        calculate_outstanding_balance(aw.session, 9999)


def test_statement_running_balance_opening_and_closing(aw):
    session = aw.session
    customer = session.scalars(select(Customer).where(Customer.code == "CUS-UK-TEST")).one()
    first = _invoice(aw, 100_000, retention_rate="10", project_code="TIU")
    second = _invoice(aw, 50_000, invoice_date="2026-10-15", due="2026-11-14")
    _receipt(aw, first, 30_000, "2026-10-15")
    _receipt(aw, second, 50_000, "2026-10-28")
    statement = generate_customer_statement(
        session, customer.id, date(2026, 10, 10), date(2026, 10, 31)
    )
    assert statement.opening_balance_minor == 90_000
    shape = [
        (e.kind, e.number, e.debit_minor, e.credit_minor, e.balance_minor)
        for e in statement.entries
    ]
    assert shape == [
        ("invoice", second.invoice_number, 50_000, 0, 140_000),
        ("receipt", "RCT-UK-0001", 0, 30_000, 110_000),
        ("receipt", "RCT-UK-0002", 0, 50_000, 60_000),
    ]
    assert statement.closing_balance_minor == 60_000
    assert statement.retention_held_minor == 10_000 and statement.currency_code == "GBP"
    whole = generate_customer_statement(session, customer.id, date(2026, 10, 1), date(2026, 10, 31))
    assert whole.opening_balance_minor == 0 and whole.closing_balance_minor == 60_000
    later = generate_customer_statement(session, customer.id, date(2026, 11, 1), date(2026, 11, 30))
    assert later.entries == []
    assert later.opening_balance_minor == later.closing_balance_minor == 60_000
    with pytest.raises(DocumentError) as info:
        generate_customer_statement(session, customer.id, date(2026, 11, 2), date(2026, 11, 1))
    assert info.value.code == "invalid_date_range"
