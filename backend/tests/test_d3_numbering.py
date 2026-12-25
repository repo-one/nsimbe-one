"""Day 3 piece P1: exchange-rate lookup, document numbering, party codes, invoice number
normalisation and the shared `DocumentError`.

The bar's identifiers and rates are read from the frozen bar folder at run time; nothing is copied.
"""

import re
from datetime import date
from pathlib import Path

import gl_world
import pytest
import yaml
from sqlalchemy import text
from test_d3_schema import (
    NOW,
    approved_po,
    ins,
    make_assignment,
    make_batch,
    make_customer_invoice,
    make_invoice,
    make_payment,
    make_po,
    make_receipt,
    make_timesheet,
    party,
    user,
)

from app.engines.errors import DocumentError
from app.engines.fx_rates import convert, rate_for
from app.engines.numbering import (
    NUMBER_SPECS,
    next_number,
    normalise_supplier_invoice_number,
    validate_number,
    validate_party_code,
)

world_template = gl_world.world_template
world = gl_world.world

BAR = Path(__file__).resolve().parents[2] / "docs" / "financial-rules" / "bar"


def _scenario(letter: str) -> dict:
    return yaml.safe_load((BAR / f"scenario-{letter}.yaml").read_text(encoding="utf-8"))


def _bar_rates() -> list[tuple[date, str]]:
    """The synthetic EURGBP table of CONVENTIONS section 4, parsed at run time."""
    rows = []
    for text_line in (BAR / "CONVENTIONS.md").read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*(\d+\.\d{4})\s*\|", text_line)
        if match:
            rows.append((date.fromisoformat(match.group(1)), match.group(2)))
    return rows


def _insert_bar_rates(world) -> list[tuple[date, str]]:
    rates = _bar_rates()
    for rate_date, rate in rates:
        ins(
            world,
            "exchange_rates",
            from_currency="EUR",
            to_currency="GBP",
            rate_date=rate_date.isoformat(),
            rate=rate,
            rate_type="daily",
            source="synthetic_bar",
            created_at=NOW,
        )
    return rates


# --- exchange rates ------------------------------------------------------------------------------


def test_the_bar_table_has_eight_rates():
    assert len(_bar_rates()) == 8


def test_rate_for_returns_the_exact_date_row_for_each_bar_rate(world):
    rates = _insert_bar_rates(world)
    for rate_date, rate in rates:
        assert rate_for(world.session, "EUR", "GBP", rate_date) == rate


def test_rate_for_the_same_currency_is_one_without_any_row(world):
    assert rate_for(world.session, "GBP", "GBP", date(2026, 10, 5)) == "1.0000"
    assert rate_for(world.session, "EUR", "EUR", date(1999, 1, 1)) == "1.0000"


def test_a_missing_date_pair_or_direction_is_rate_not_found_with_no_fallback(world):
    _insert_bar_rates(world)
    for from_currency, to_currency, on in (
        ("EUR", "GBP", date(2026, 10, 6)),  # between two bar dates: no nearest-date fallback
        ("EUR", "GBP", date(2026, 9, 14)),
        ("GBP", "EUR", date(2026, 10, 5)),  # the reverse direction is not derived
        ("USD", "GBP", date(2026, 10, 5)),
    ):
        with pytest.raises(DocumentError) as caught:
            rate_for(world.session, from_currency, to_currency, on)
        error = caught.value
        assert (error.code, error.http_status, error.state_changed) == (
            "rate_not_found",
            422,
            False,
        )
        assert from_currency in error.message and to_currency in error.message
        assert on.isoformat() in error.message
        assert error.extra == {
            "from_currency": from_currency,
            "to_currency": to_currency,
            "rate_date": on.isoformat(),
        }


def test_convert_is_the_ledger_half_up_rule_and_reproduces_the_bar_a_conversion(world):
    _insert_bar_rates(world)
    scenario = _scenario("A")
    invoice_date = date.fromisoformat(scenario["inputs"]["supplier_invoice"]["date"])
    rate = rate_for(world.session, "EUR", "GBP", invoice_date)
    figures = scenario["expected"]["figures"]
    assert (
        convert(figures["invoice_amount_eur_minor"], rate) == figures["invoice_gbp_at_0_8650_minor"]
    )
    assert convert(5, "0.5000") == 3  # 2.5 rounds half up
    assert convert(-5, "0.5000") == -3
    with pytest.raises(TypeError):
        convert(5, 0.5)  # a float rate is refused


# --- document numbers ---------------------------------------------------------------------


def _bar_identifiers() -> dict[str, tuple[str, date]]:
    """doc type -> (the bar's identifier, a date in its year), read from the YAML."""
    a, b, c = _scenario("A")["inputs"], _scenario("B")["inputs"], _scenario("C")["inputs"]
    return {
        "purchase_order": (a["purchase_order"]["id"], date(2026, 9, 28)),
        "goods_receipt": (a["goods_received"]["id"], date(2026, 10, 2)),
        "supplier_payment": (a["payment"]["id"], date(2026, 10, 26)),
        "contractor_assignment": (b["assignment"]["id"], date(2026, 9, 1)),
        "timesheet": (b["timesheet"]["id"], date(2026, 10, 23)),
        "self_bill": (b["payable_document"]["id"], date(2026, 10, 26)),
        "customer_invoice": (c["invoice"]["id"], date(2026, 10, 9)),
    }


def test_every_bar_identifier_is_a_valid_unused_number(world):
    for doc_type, (identifier, on) in _bar_identifiers().items():
        assert validate_number(world.session, world.mcuk, doc_type, identifier, on) == identifier


def test_next_number_for_each_series_starts_at_one_and_pads(world):
    on = date(2026, 10, 1)
    expected = {
        "purchase_order": "PO-UK-2026-0001",
        "goods_receipt": "GRN-UK-2026-0001",
        "payment_batch": "PB-UK-2026-0001",
        "supplier_payment": "PAY-UK-0001",
        "customer_invoice": "INV-UK-0001",
        "customer_receipt": "RCT-UK-0001",
        "contractor_assignment": "ASG-UK-2026-001",
        "timesheet": "TS-UK-2026-0001",
        "self_bill": "SB-UK-2026-0001",
    }
    assert set(expected) == set(NUMBER_SPECS)
    for doc_type, number in expected.items():
        assert next_number(world.session, world.mcuk, doc_type, on) == number


def test_the_next_payment_number_continues_after_a_user_supplied_bar_number(world):
    scenario = _scenario("A")
    bar_payment = scenario["inputs"]["payment"]["id"]
    assert re.fullmatch(r"PAY-UK-\d{4}", bar_payment)
    on = date(2026, 10, 26)
    assert validate_number(world.session, world.mcuk, "supplier_payment", bar_payment, on)
    make_payment(world, make_batch(world), payment_number=bar_payment)
    digits = int(bar_payment.rsplit("-", 1)[1])
    assert next_number(world.session, world.mcuk, "supplier_payment", on) == f"PAY-UK-{digits + 1}"
    with pytest.raises(DocumentError) as caught:
        validate_number(world.session, world.mcuk, "supplier_payment", bar_payment, on)
    assert (caught.value.code, caught.value.http_status) == ("number_in_use", 409)


def test_the_highest_number_wins_gaps_are_not_filled_and_growth_passes_9999(world):
    on = date(2026, 10, 1)
    for number in ("PAY-UK-0003", "PAY-UK-0007", "PAY-UK-0001"):
        make_payment(world, make_batch(world), payment_number=number)
    assert next_number(world.session, world.mcuk, "supplier_payment", on) == "PAY-UK-0008"
    make_payment(world, make_batch(world), payment_number="PAY-UK-9999")
    assert next_number(world.session, world.mcuk, "supplier_payment", on) == "PAY-UK-10000"


def test_year_scoped_series_restart_each_year(world):
    po = make_po(world, po_number="PO-UK-2026-0412")
    assert po
    assert (
        next_number(world.session, world.mcuk, "purchase_order", date(2026, 9, 28))
        == "PO-UK-2026-0413"
    )
    assert (
        next_number(world.session, world.mcuk, "purchase_order", date(2027, 1, 4))
        == "PO-UK-2027-0001"
    )
    assert (
        next_number(world.session, world.mcuk, "purchase_order", date(2025, 12, 31))
        == "PO-UK-2025-0001"
    )
    make_po(world, po_number="PO-UK-2027-0005")
    assert (
        next_number(world.session, world.mcuk, "purchase_order", date(2027, 1, 4))
        == "PO-UK-2027-0006"
    )
    assert (
        next_number(world.session, world.mcuk, "purchase_order", date(2026, 9, 28))
        == "PO-UK-2026-0413"
    )


def test_year_scoping_for_grn_pb_ts_sb_and_asg(world):
    po, _ = approved_po(world)
    ins(
        world,
        "goods_receipts",
        company_id=world.mcuk,
        grn_number="GRN-UK-2026-0791",
        purchase_order_id=po,
        received_date="2026-10-02",
        received_by_user_id=user(world, "hannah.doyle"),
        created_at=NOW,
    )
    make_batch(world, batch_number="PB-UK-2026-0042")
    assignment = make_assignment(world, assignment_number="ASG-UK-2026-031")
    timesheet = make_timesheet(world, assignment, timesheet_number="TS-UK-2026-0457")
    contractor = party(world, "contractors", "CON-UK-TEST")
    ins(
        world,
        "supplier_invoices",
        company_id=world.mcuk,
        invoice_type="self_billed",
        contractor_id=contractor,
        counterparty_code="CON-UK-TEST",
        supplier_invoice_number="SB-UK-2026-0457",
        normalised_number="SBUK20260457",
        invoice_date="2026-10-26",
        due_date="2026-11-25",
        currency_code="GBP",
        exchange_rate="1.0000",
        total_minor=875000,
        functional_total_minor=875000,
        timesheet_id=timesheet,
        prepared_by_user_id=user(world, "hannah.doyle"),
        prepared_at=NOW,
        created_at=NOW,
        updated_at=NOW,
    )
    # A supplier's own invoice number that looks like a self-bill number does not move the series.
    make_invoice(world, supplier_invoice_number="SB-UK-2026-0999", normalised_number="SB0999")
    session = world.session
    this_year, next_year = date(2026, 10, 26), date(2027, 3, 1)
    for doc_type, current, following in (
        ("goods_receipt", "GRN-UK-2026-0792", "GRN-UK-2027-0001"),
        ("payment_batch", "PB-UK-2026-0043", "PB-UK-2027-0001"),
        ("timesheet", "TS-UK-2026-0458", "TS-UK-2027-0001"),
        ("self_bill", "SB-UK-2026-0458", "SB-UK-2027-0001"),
        ("contractor_assignment", "ASG-UK-2026-032", "ASG-UK-2027-001"),
    ):
        assert next_number(session, world.mcuk, doc_type, this_year) == current, doc_type
        assert next_number(session, world.mcuk, doc_type, next_year) == following, doc_type


def test_unyeared_series_ignore_the_year_and_other_series(world):
    make_customer_invoice(world, invoice_number="INV-UK-1195")
    make_receipt(world, receipt_number="RCT-UK-0007")
    session = world.session
    assert next_number(session, world.mcuk, "customer_invoice", date(2026, 10, 9)) == "INV-UK-1196"
    assert next_number(session, world.mcuk, "customer_invoice", date(2030, 1, 1)) == "INV-UK-1196"
    assert next_number(session, world.mcuk, "customer_receipt", date(2026, 10, 9)) == "RCT-UK-0008"


@pytest.mark.parametrize(("company", "prefix"), [("MCUK", "UK"), ("MIEG", "EU"), ("MPME", "ME")])
def test_the_prefix_comes_from_the_company(world, company, prefix):
    on = date(2026, 10, 1)
    company_id = world.company_ids[company]
    assert next_number(world.session, company_id, "purchase_order", on) == f"PO-{prefix}-2026-0001"
    assert next_number(world.session, company_id, "supplier_payment", on) == f"PAY-{prefix}-0001"
    good = f"INV-{prefix}-0100"
    assert validate_number(world.session, company_id, "customer_invoice", good, on) == good


def test_a_number_with_another_companys_prefix_is_invalid(world):
    with pytest.raises(DocumentError) as caught:
        validate_number(
            world.session, world.mcuk, "purchase_order", "PO-EU-2026-0001", date(2026, 10, 1)
        )
    assert (caught.value.code, caught.value.http_status) == ("invalid_number", 422)


@pytest.mark.parametrize(
    ("doc_type", "number"),
    [
        ("purchase_order", "PO-UK-2026-12"),  # too few digits
        ("purchase_order", "PO-UK-2026-0000"),  # zero
        ("purchase_order", "po-uk-2026-0001"),  # lower case
        ("purchase_order", "PO-UK-26-0001"),  # short year
        ("purchase_order", "PO-UK-0001"),  # year missing
        ("purchase_order", "GRN-UK-2026-0001"),  # another series
        ("purchase_order", "PO-UK-2026-0001 "),  # trailing space
        ("purchase_order", "PO-UK-2026-0001\n"),  # trailing newline
        ("purchase_order", "PO-UK-2026-123456789"),  # too many digits
        ("supplier_payment", "PAY-UK-2026-0001"),  # a year where none belongs
        ("supplier_payment", "PAY-UK-12"),
        ("customer_invoice", "INV-UK-ABCD"),
        ("contractor_assignment", "ASG-UK-2026-31"),
        ("timesheet", "TS-UK-2026-457"),
        ("self_bill", "SB-UK-2026-0457-1"),
        ("goods_receipt", ""),
    ],
)
def test_invalid_formats_are_refused_with_the_expected_format(world, doc_type, number):
    with pytest.raises(DocumentError) as caught:
        validate_number(world.session, world.mcuk, doc_type, number, date(2026, 10, 1))
    error = caught.value
    assert (error.code, error.http_status, error.state_changed) == ("invalid_number", 422, False)
    assert "expected_format" in error.extra or "zero" in error.message


def test_the_year_of_a_number_must_match_the_document_date(world):
    with pytest.raises(DocumentError) as caught:
        validate_number(
            world.session, world.mcuk, "purchase_order", "PO-UK-2025-0001", date(2026, 1, 5)
        )
    assert caught.value.code == "invalid_number"
    assert "2026" in caught.value.message
    assert (
        validate_number(
            world.session, world.mcuk, "purchase_order", "PO-UK-2025-0001", date(2025, 12, 31)
        )
        == "PO-UK-2025-0001"
    )


def test_a_used_number_is_refused_whatever_the_status_and_other_series_are_unaffected(world):
    make_po(world, po_number="PO-UK-2026-0100", status="draft")
    on = date(2026, 10, 1)
    with pytest.raises(DocumentError) as caught:
        validate_number(world.session, world.mcuk, "purchase_order", "PO-UK-2026-0100", on)
    assert (caught.value.code, caught.value.http_status) == ("number_in_use", 409)
    assert validate_number(world.session, world.mcuk, "purchase_order", "PO-UK-2026-0101", on)
    assert validate_number(world.session, world.mcuk, "goods_receipt", "GRN-UK-2026-0100", on)
    # A standard supplier invoice with a self-bill looking number does not use the SB number.
    make_invoice(world, supplier_invoice_number="SB-UK-2026-0100", normalised_number="SBX")
    assert validate_number(world.session, world.mcuk, "self_bill", "SB-UK-2026-0100", on)


def test_an_unknown_document_type_or_company_is_an_error(world):
    with pytest.raises(DocumentError) as caught:
        next_number(world.session, world.mcuk, "quote", date(2026, 10, 1))
    assert caught.value.code == "unknown_document_type"
    with pytest.raises(DocumentError) as caught:
        next_number(world.session, 9999, "purchase_order", date(2026, 10, 1))
    assert (caught.value.code, caught.value.http_status) == ("not_found", 404)


def test_next_numbers_use_the_database_not_a_counter(world):
    on = date(2026, 10, 1)
    assert next_number(world.session, world.mcuk, "purchase_order", on) == "PO-UK-2026-0001"
    assert next_number(world.session, world.mcuk, "purchase_order", on) == "PO-UK-2026-0001"
    make_po(world, po_number="PO-UK-2026-0001")
    assert next_number(world.session, world.mcuk, "purchase_order", on) == "PO-UK-2026-0002"
    world.session.execute(text("DELETE FROM purchase_orders"))
    world.session.commit()
    assert next_number(world.session, world.mcuk, "purchase_order", on) == "PO-UK-2026-0001"


# --- party codes and invoice numbers --------------------------------------------------------


def test_bar_party_codes_are_valid_for_their_kind():
    a, b, c = _scenario("A")["inputs"], _scenario("B")["inputs"], _scenario("C")["inputs"]
    assert validate_party_code(a["supplier"]["code"], "supplier") == a["supplier"]["code"]
    assert validate_party_code(b["contractor"]["code"], "contractor") == b["contractor"]["code"]
    assert validate_party_code(c["customer"]["code"], "customer") == c["customer"]["code"]
    assert validate_party_code("SUP-GB-AB")
    assert validate_party_code("CUS-IE-ABCDEFGHIJKL")


@pytest.mark.parametrize(
    "code",
    [
        "SUP-UK-A",
        "SUP-UK-ABCDEFGHIJKLM",
        "SUP-UK-abc",
        "SUP-UKX-ABC",
        "SUP-U-ABC",
        "SUP-UK-AB-C",
        "XYZ-UK-ABC",
        "SUP-UK-AB CD",
        "sup-uk-abc",
        "SUP-UK-ABC\n",
        "",
        None,
    ],
)
def test_invalid_party_codes_are_refused(code):
    with pytest.raises(DocumentError) as caught:
        validate_party_code(code)
    assert (caught.value.code, caught.value.http_status) == ("invalid_party_code", 422)


def test_a_party_code_of_the_wrong_kind_is_refused():
    with pytest.raises(DocumentError) as caught:
        validate_party_code("CUS-UK-THAMES", "supplier")
    assert caught.value.code == "invalid_party_code"


def test_supplier_invoice_numbers_normalise_for_the_duplicate_check():
    bar = _scenario("A")["inputs"]["supplier_invoice"]["id"]
    assert normalise_supplier_invoice_number(bar) == re.sub(r"[-/. ]", "", bar).upper()
    assert normalise_supplier_invoice_number(
        " rb-2026/88213 "
    ) == normalise_supplier_invoice_number(bar)
    assert normalise_supplier_invoice_number("inv 12.3 / a-b") == "INV123AB"
    assert normalise_supplier_invoice_number("A\tB") == "AB"
    assert normalise_supplier_invoice_number("x" * 40) == "X" * 40


@pytest.mark.parametrize("number", ["", "   ", "---", "./ ", "x" * 41, None])
def test_unusable_supplier_invoice_numbers_are_refused(number):
    with pytest.raises(DocumentError) as caught:
        normalise_supplier_invoice_number(number)
    assert (caught.value.code, caught.value.http_status) == ("invalid_number", 422)


def test_document_error_carries_code_message_status_extra_and_no_state_change():
    error = DocumentError("x", "message", 409, {"a": 1})
    assert (error.code, error.message, error.http_status, error.extra) == (
        "x",
        "message",
        409,
        {"a": 1},
    )
    assert error.state_changed is False
    assert str(error) == "message"
    assert DocumentError("y", "m", 422).extra == {}
