"""Day 4 P1: CSV parsing, R0 duplicates, preview, import and bank account / mapping validation."""

from datetime import date
from types import SimpleNamespace

import ap_world
import bank_world
import gl_world
import pytest
from bank_world import (
    amount_text,
    ensure_bank_account,
    standard_mapping,
    standard_mapping_row,
    statement_data,
)
from sqlalchemy import select

from app.engines.banking import accounts, statements
from app.engines.errors import DocumentError
from app.models import (
    AuditLog,
    BankAccount,
    BankStatement,
    BankTransaction,
    ReconciliationRule,
    StatementImportMapping,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
bank_template = bank_world.bank_template
bank = bank_world.bank


def mapping(**overrides):
    base = {
        "has_header": True,
        "delimiter": ",",
        "date_format": "YYYY-MM-DD",
        "col_bank_txn_id": "Transaction ID",
        "col_date": "Date",
        "col_reference": "Reference",
        "col_amount": "Amount",
        "col_debit": None,
        "col_credit": None,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def parse(text, **kw):
    return statements.parse_statement_csv(text, kw.pop("mapping", mapping()), **kw)


HEADER = "Transaction ID,Date,Reference,Amount\n"


def refused(code, call, *args, **kwargs):
    with pytest.raises(DocumentError) as raised:
        call(*args, **kwargs)
    assert raised.value.code == code, raised.value.message
    return raised.value


# --- parsing -------------------------------------------------------------------------------


def test_a_clean_file_parses_to_minor_units():
    parsed = parse(HEADER + "T1,2026-10-02,HARBOUR INV-1,36000.00\nT2,2026-10-06,PAY,-18450.5\n")
    assert [r.amount_minor for r in parsed.rows] == [3600000, -1845050]
    assert [r.row_number for r in parsed.rows] == [1, 2]
    assert parsed.rows[0].txn_date == date(2026, 10, 2) and not parsed.errors


def test_amounts_are_never_floats():
    parsed = parse(
        HEADER + "T1,2026-10-02,X,0.10\nT2,2026-10-02,X,0.20\nT3,2026-10-02,X,1234567.89\n"
    )
    assert [r.amount_minor for r in parsed.rows] == [10, 20, 123456789]
    assert all(isinstance(r.amount_minor, int) for r in parsed.rows)


def test_bom_blank_lines_and_crlf_are_tolerated():
    text = (
        "﻿"
        + HEADER.replace("\n", "\r\n")
        + "\r\nT1,2026-10-02,A,1.00\r\n\r\n\r\nT2,2026-10-03,B,2.00\r\n"
    )
    parsed = parse(text)
    assert [r.bank_txn_id for r in parsed.rows] == ["T1", "T2"]
    assert [r.row_number for r in parsed.rows] == [1, 2]  # blank lines are not rows
    assert parsed.rows[1].line_number == 6  # but the physical line is kept for messages


def test_thousands_commas_inside_quotes_are_read_but_a_decimal_comma_is_refused():
    parsed = parse(
        HEADER + 'T1,2026-10-02,A,"1,234.50"\nT2,2026-10-02,B,"12,50"\nT3,2026-10-02,C,"1,23.00"\n'
    )
    assert parsed.rows[0].amount_minor == 123450
    assert [e.code for e in parsed.errors] == ["invalid_amount", "invalid_amount"]
    assert {e.row_number for e in parsed.errors} == {2, 3}


@pytest.mark.parametrize(
    "text", ["12.345", "1e3", "NaN", "Infinity", "abc", "12.", ".5", "(5.00)", "1 000.00", "£5.00"]
)
def test_bad_amounts_are_row_errors(text):
    parsed = parse(HEADER + f'T1,2026-10-02,A,"{text}"\n')
    assert [e.code for e in parsed.errors] == ["invalid_amount"] and parsed.rows[
        0
    ].amount_minor is None


def test_three_decimal_places_are_a_row_error_even_with_trailing_zero():
    parsed = parse(HEADER + "T1,2026-10-02,A,10.500\n")
    assert [e.code for e in parsed.errors] == ["invalid_amount"]


def test_zero_missing_and_huge_amounts_are_row_errors():
    parsed = parse(
        HEADER + "T1,2026-10-02,A,0.00\nT2,2026-10-02,B,\nT3,2026-10-02,C,99999999999999.00\n"
    )
    assert [e.code for e in parsed.errors] == ["zero_amount", "amount_missing", "amount_too_large"]


@pytest.mark.parametrize(
    "text", ["2026-13-01", "2026-02-30", "02/10/2026", "2026-1-5", "yesterday", ""]
)
def test_bad_dates_are_row_errors(text):
    parsed = parse(HEADER + f"T1,{text},A,1.00\n")
    assert [e.code for e in parsed.errors] == ["invalid_date"]


def test_the_other_date_format_is_day_first_and_strict():
    uk = mapping(date_format="DD/MM/YYYY")
    parsed = parse(
        HEADER + "T1,31/10/2026,A,1.00\nT2,2026-10-31,B,1.00\nT3,31/13/2026,C,1.00\n", mapping=uk
    )
    assert parsed.rows[0].txn_date == date(2026, 10, 31)
    assert [e.row_number for e in parsed.errors] == [2, 3]


def test_dates_outside_the_statement_period_are_row_errors():
    parsed = parse(
        HEADER + "T1,2026-09-30,A,1.00\nT2,2026-10-15,B,1.00\nT3,2026-11-01,C,1.00\n",
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
    )
    assert [(e.row_number, e.code) for e in parsed.errors] == [
        (1, "date_outside_period"),
        (3, "date_outside_period"),
    ]


def test_debit_and_credit_columns_credit_is_money_in():
    dc = mapping(col_amount=None, col_debit="Debit", col_credit="Credit")
    text = (
        "Transaction ID,Date,Reference,Debit,Credit\n"
        "T1,2026-10-02,PAID,100.00,\n"
        "T2,2026-10-02,RECEIVED,,250.50\n"
        "T3,2026-10-02,ZERO CREDIT,75.00,0.00\n"
    )
    parsed = parse(text, mapping=dc)
    assert [r.amount_minor for r in parsed.rows] == [-10000, 25050, -7500]
    assert not parsed.errors


def test_debit_credit_row_errors():
    dc = mapping(col_amount=None, col_debit="Debit", col_credit="Credit")
    text = (
        "Transaction ID,Date,Reference,Debit,Credit\n"
        "T1,2026-10-02,BOTH,10.00,10.00\n"
        "T2,2026-10-02,NEITHER,,\n"
        "T3,2026-10-02,NEGATIVE,-5.00,\n"
    )
    parsed = parse(text, mapping=dc)
    assert [e.code for e in parsed.errors] == [
        "debit_and_credit",
        "amount_missing",
        "invalid_amount",
    ]


def test_semicolon_delimiter_and_header_names_in_any_case_and_order():
    semi = mapping(delimiter=";", col_amount="amount", col_date="DATE")
    parsed = parse("Reference;Amount;Date;Transaction ID\nPAY X;5.00;2026-10-02;T9\n", mapping=semi)
    assert parsed.rows[0].bank_txn_id == "T9" and parsed.rows[0].amount_minor == 500
    assert parsed.rows[0].reference == "PAY X"


def test_tab_delimiter():
    tab = mapping(delimiter="\t")
    parsed = parse(
        "Transaction ID\tDate\tReference\tAmount\nT1\t2026-10-02\tA B\t3.00\n", mapping=tab
    )
    assert parsed.rows[0].amount_minor == 300


def test_one_based_indexes_without_a_header():
    idx = mapping(
        has_header=False, col_bank_txn_id="2", col_date="1", col_reference="4", col_amount="3"
    )
    parsed = parse("2026-10-02,T1,-4.00,SOME REF\n", mapping=idx)
    assert parsed.rows[0].bank_txn_id == "T1" and parsed.rows[0].amount_minor == -400
    assert parsed.rows[0].reference == "SOME REF"


def test_a_missing_header_column_is_a_file_error():
    refused("missing_column", parse, "Id,Date,Reference,Amount\nT1,2026-10-02,A,1.00\n")


def test_short_rows_are_row_errors_not_crashes():
    parsed = parse(HEADER + "T1,2026-10-02\nT2,2026-10-02,A,1.00\n")
    assert [e.code for e in parsed.errors] == ["missing_cell", "missing_cell"][: len(parsed.errors)]
    assert parsed.rows[1].ok and not parsed.rows[0].ok


def test_missing_and_overlong_transaction_ids():
    parsed = parse(
        HEADER + f",2026-10-02,A,1.00\n{'X' * 31},2026-10-02,A,1.00\n{'X' * 30},2026-10-02,A,1.00\n"
    )
    assert [e.code for e in parsed.errors] == ["missing_transaction_id", "transaction_id_too_long"]


def test_empty_header_only_and_oversized_files_are_refused():
    refused("empty_file", parse, "")
    refused("no_rows", parse, HEADER)
    refused("file_too_large", parse, HEADER + "T1,2026-10-02," + "A" * 1_000_000 + ",1.00\n")
    rows = "".join(f"T{n},2026-10-02,A,1.00\n" for n in range(statements.MAX_ROWS + 1))
    refused("too_many_rows", parse, HEADER + rows)
    assert len(parse(HEADER + rows[: rows.rindex("T")]).rows) == statements.MAX_ROWS


def test_a_non_string_file_is_refused():
    refused("invalid_file", parse, b"bytes")


# --- R0 --------------------------------------------------------------------------------------


def test_identify_duplicates_within_the_file_points_at_the_first_occurrence(bank):
    account = ensure_bank_account(bank)
    rows = parse(
        HEADER
        + "A,2026-10-02,X,1.00\nB,2026-10-02,X,1.00\nA,2026-10-03,X,1.00\nA,2026-10-04,X,1.00\n"
    ).rows
    found = statements.identify_duplicates(bank.session, account.id, rows)
    assert found == {
        3: statements.Duplicate(3, 1, None),
        4: statements.Duplicate(4, 1, None),
    }


def test_identify_duplicates_against_earlier_transactions_of_the_account(bank):
    account = ensure_bank_account(bank)
    first = statements.import_bank_statement(bank.session, bank.harriet, _small(bank, account))
    stored = bank.session.scalars(
        select(BankTransaction).where(BankTransaction.statement_id == first.id)
    ).first()
    rows = parse(HEADER + f"{stored.bank_txn_id},2026-11-02,X,1.00\nNEW,2026-11-02,X,1.00\n").rows
    found = statements.identify_duplicates(bank.session, account.id, rows)
    assert found == {1: statements.Duplicate(1, None, stored.id)}


def test_a_transaction_id_of_another_bank_account_is_not_a_duplicate(bank):
    first = ensure_bank_account(bank)
    other = ensure_bank_account(
        bank, code="BA-UK-GBP-02", gl_account_code="1020", currency_code="GBP"
    )
    statements.import_bank_statement(bank.session, bank.harriet, _small(bank, first))
    rows = parse(HEADER + "T1,2026-10-02,X,1.00\n").rows
    assert statements.identify_duplicates(bank.session, other.id, rows) == {}


# --- preview and import ----------------------------------------------------------------------


def _small(bank, account, **overrides):
    text = HEADER + "T1,2026-10-02,PAYMENT IN,100.00\nT2,2026-10-05,PAYMENT OUT,-30.00\n"
    base = {
        "csv_text": text,
        "opening_balance": "1000.00",
        "closing_balance": "1070.00",
        "statement_reference": "SMALL-1",
        "file_name": "small.csv",
        "period_start": "2026-10-01",
        "period_end": "2026-10-31",
    }
    base.update(overrides)
    return statement_data(bank, account, **base)


def test_preview_saves_nothing_and_reports_rows_duplicates_and_the_balance_check(bank):
    account = ensure_bank_account(bank)
    data = statement_data(bank, account)
    audits_before = len(bank.session.scalars(select(AuditLog)).all())
    preview = statements.preview_bank_statement(bank.session, bank.harriet, data)
    assert len(preview.rows) == 11 and preview.errors == []
    assert list(preview.duplicates) == [3] and preview.duplicates[3].of_row_number == 2
    assert preview.balance["agrees"] and preview.balance["rows_counted"] == 10
    assert preview.balance["difference_minor"] == 0 and "agrees" in preview.balance["message"]
    assert preview.can_import and preview.currency_code == "GBP"
    assert bank.session.scalars(select(BankStatement)).all() == []
    assert bank.session.scalars(select(BankTransaction)).all() == []
    assert len(bank.session.scalars(select(AuditLog)).all()) == audits_before


def test_preview_blocks_an_unbalanced_statement_and_says_by_how_much(bank):
    account = ensure_bank_account(bank)
    preview = statements.preview_bank_statement(
        bank.session, bank.harriet, _small(bank, account, closing_balance="1070.01")
    )
    assert not preview.can_import
    assert [b["code"] for b in preview.blocking] == ["statement_unbalanced"]
    assert preview.balance["difference_minor"] == 1 and not preview.balance["agrees"]


def test_preview_lists_every_row_error_and_blocks(bank):
    account = ensure_bank_account(bank)
    preview = statements.preview_bank_statement(
        bank.session,
        bank.harriet,
        _small(bank, account, csv_text=HEADER + "T1,not-a-date,A,1.00\nT2,2026-10-02,B,1.234\n"),
    )
    assert [e.code for e in preview.errors] == ["invalid_date", "invalid_amount"]
    assert [b["code"] for b in preview.blocking] == ["statement_has_errors"]


def test_import_refuses_row_errors_and_stores_nothing(bank):
    account = ensure_bank_account(bank)
    error = refused(
        "statement_has_errors",
        statements.import_bank_statement,
        bank.session,
        bank.harriet,
        _small(bank, account, csv_text=HEADER + "T1,2026-10-02,A,1.234\n"),
    )
    assert error.http_status == 422 and error.extra["errors"][0]["row_number"] == 1
    assert bank.session.scalars(select(BankStatement)).all() == []


def test_import_refuses_an_unbalanced_statement(bank):
    account = ensure_bank_account(bank)
    error = refused(
        "statement_unbalanced",
        statements.import_bank_statement,
        bank.session,
        bank.harriet,
        _small(bank, account, opening_balance="999.00"),
    )
    assert error.http_status == 422 and error.extra["balance"]["difference_minor"] == 100
    assert bank.session.scalars(select(BankTransaction)).all() == []


def test_the_same_file_twice_is_409_statement_already_imported(bank):
    account = ensure_bank_account(bank)
    statements.import_bank_statement(bank.session, bank.harriet, _small(bank, account))
    error = refused(
        "statement_already_imported",
        statements.import_bank_statement,
        bank.session,
        bank.harriet,
        _small(
            bank,
            account,
            statement_reference="SMALL-2",
            period_start="2026-11-01",
            period_end="2026-11-30",
        ),
    )
    assert error.http_status == 409
    # the preview says so too
    preview = statements.preview_bank_statement(
        bank.session,
        bank.harriet,
        _small(bank, account, period_start="2026-12-01", period_end="2026-12-31"),
    )
    assert "statement_already_imported" in [b["code"] for b in preview.blocking]


def test_an_overlapping_period_is_409_and_an_adjoining_one_is_fine(bank):
    account = ensure_bank_account(bank)
    statements.import_bank_statement(bank.session, bank.harriet, _small(bank, account))
    other_file = HEADER + "N1,2026-11-02,PAY,5.00\n"
    overlap = _small(
        bank, account, csv_text=other_file, opening_balance="1070.00", closing_balance="1075.00",
        period_start="2026-10-31", period_end="2026-11-30",
    )  # fmt: skip
    error = refused(
        "statement_period_overlap",
        statements.import_bank_statement,
        bank.session,
        bank.harriet,
        overlap,
    )
    assert error.http_status == 409
    adjoining = dict(overlap, period_start="2026-11-01")
    second = statements.import_bank_statement(bank.session, bank.harriet, adjoining)
    assert second.opening_balance_minor == 107000


def test_import_stores_every_row_with_duplicates_marked_and_audits(bank):
    account = ensure_bank_account(bank)
    statement = statements.import_bank_statement(
        bank.session, bank.harriet, statement_data(bank, account)
    )
    rows = list(
        bank.session.scalars(
            select(BankTransaction)
            .where(BankTransaction.statement_id == statement.id)
            .order_by(BankTransaction.row_number)
        )
    )
    assert len(rows) == statement.rows_imported == 11 and statement.duplicates_excluded == 1
    duplicate = rows[2]
    assert duplicate.status == "duplicate" and duplicate.duplicate_of_id == rows[1].id
    assert all(r.status == "unmatched" for r in rows if r is not duplicate)
    assert all(r.currency_code == "GBP" and r.company_id == account.company_id for r in rows)
    assert len(statement.file_sha256) == 64 and statement.imported_by_user_id == bank.harriet
    assert statement.mapping_id == standard_mapping_row(bank, account).id
    audit = bank.session.scalars(
        select(AuditLog).where(AuditLog.action == "bank_statement.imported")
    ).one()
    assert audit.company_id == account.company_id and audit.entity_id == str(statement.id)


def test_a_duplicate_of_an_earlier_statements_row_is_stored_as_a_duplicate(bank):
    account = ensure_bank_account(bank)
    first = statements.import_bank_statement(bank.session, bank.harriet, _small(bank, account))
    original = bank.session.scalars(
        select(BankTransaction).where(
            BankTransaction.statement_id == first.id, BankTransaction.row_number == 1
        )
    ).one()
    text = (
        HEADER
        + f"{original.bank_txn_id},2026-11-03,SAME ID AGAIN,100.00\nN2,2026-11-04,OTHER,5.00\n"
    )
    second = statements.import_bank_statement(
        bank.session,
        bank.harriet,
        _small(bank, account, csv_text=text, opening_balance="1070.00", closing_balance="1075.00",
               statement_reference="SMALL-2", period_start="2026-11-01", period_end="2026-11-30"),
    )  # fmt: skip
    stored = list(
        bank.session.scalars(
            select(BankTransaction)
            .where(BankTransaction.statement_id == second.id)
            .order_by(BankTransaction.row_number)
        )
    )
    assert stored[0].status == "duplicate" and stored[0].duplicate_of_id == original.id
    assert second.duplicates_excluded == 1 and second.rows_imported == 2


def test_import_refuses_an_unknown_inactive_or_foreign_mapping_account(bank):
    account = ensure_bank_account(bank)
    refused(
        "not_found",
        statements.import_bank_statement,
        bank.session,
        1,
        dict(_small(bank, account), bank_account_id=999),
    )
    other = ensure_bank_account(bank, code="BA-UK-GBP-02", gl_account_code="1020")
    refused(
        "mapping_wrong_account",
        statements.import_bank_statement,
        bank.session,
        bank.harriet,
        dict(_small(bank, account), bank_account_id=other.id),
    )
    accounts.update_bank_account(bank.session, bank.harriet, account.id, {"is_active": False})
    refused(
        "bank_account_inactive",
        statements.import_bank_statement,
        bank.session,
        bank.harriet,
        _small(bank, account),
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("opening_balance", 1000.0),
        ("closing_balance", "12.345"),
        ("opening_balance", "abc"),
        ("closing_balance", None),
    ],
)
def test_balances_must_be_decimal_strings_with_two_places(bank, field, value):
    account = ensure_bank_account(bank)
    refused(
        "invalid_amount",
        statements.preview_bank_statement,
        bank.session,
        bank.harriet,
        _small(bank, account, **{field: value}),
    )


def test_a_negative_opening_balance_is_allowed(bank):
    account = ensure_bank_account(bank)
    statement = statements.import_bank_statement(
        bank.session,
        bank.harriet,
        _small(bank, account, opening_balance="-500.00", closing_balance="-430.00"),
    )
    assert statement.opening_balance_minor == -50000


def test_amount_text_round_trips_the_bar_minors():
    assert (
        amount_text(-1845000) == "-18450.00"
        and amount_text(5) == "0.05"
        and amount_text(-7) == "-0.07"
    )


# --- bank accounts, rules, mappings ----------------------------------------------------------


def _account_data(bank, **overrides):
    data = {
        "company_id": bank.mcuk,
        "code": "BA-UK-GBP-01",
        "name": "Operating",
        "bank_name": "Synthetic Bank plc (demo)",
        "masked_account_number": "SYN-****1234",
        "currency_code": "GBP",
        "purpose": "operating",
        "gl_account_code": "1010",
    }
    data.update(overrides)
    return data


def test_create_bank_account_with_default_rules_and_audit(bank):
    account = accounts.create_bank_account(bank.session, bank.harriet, _account_data(bank))
    rules = accounts.get_reconciliation_rules(bank.session, account.id)
    assert (rules.date_tolerance_days, rules.fee_keywords) == (3, "FEE,CHARGE")
    from app.models import ChartOfAccount

    assert bank.session.get(ChartOfAccount, rules.fee_account_id).code == "6500"
    assert bank.session.get(ChartOfAccount, rules.suspense_account_id).code == "2900"
    actions = [a.action for a in bank.session.scalars(select(AuditLog))]
    assert "bank_account.created" in actions and "bank_account.rules_created" in actions


@pytest.mark.parametrize(
    "overrides,code",
    [
        ({"code": "BA-UK-GBP-1"}, "invalid_bank_account_code"),
        ({"code": "ba-uk-gbp-01"}, "invalid_bank_account_code"),
        ({"code": "BA-EU-GBP-01"}, "invalid_bank_account_code"),  # not MCUK's prefix
        (
            {"code": "BA-UK-EUR-01"},
            "invalid_bank_account_code",
        ),  # currency differs from the account
        ({"code": "BA-XX-GBP-01"}, "invalid_bank_account_code"),
        ({"currency_code": "ZZZ"}, "unknown_currency"),
        ({"gl_account_code": "4000"}, "invalid_gl_account"),  # not an asset account
        ({"gl_account_code": "9999"}, "invalid_gl_account"),
        ({"gl_account_code": None}, "invalid_gl_account"),
        ({"purpose": "savings"}, "invalid_purpose"),
        ({"masked_account_number": "12345678"}, "invalid_masked_number"),
        ({"name": "  "}, "invalid_text"),
        ({"company_id": 999}, "not_found"),
    ],
)
def test_create_bank_account_validation(bank, overrides, code):
    refused(
        code,
        accounts.create_bank_account,
        bank.session,
        bank.harriet,
        _account_data(bank, **overrides),
    )


def test_bank_account_code_and_gl_account_are_unique(bank):
    accounts.create_bank_account(bank.session, bank.harriet, _account_data(bank))
    refused(
        "duplicate_code",
        accounts.create_bank_account,
        bank.session,
        bank.harriet,
        _account_data(bank, gl_account_code="1020"),
    )
    refused(
        "duplicate_gl_account",
        accounts.create_bank_account,
        bank.session,
        bank.harriet,
        _account_data(bank, code="BA-UK-GBP-02"),
    )


def test_an_inactive_gl_account_is_refused(bank):
    from app.models import ChartOfAccount

    bank.session.scalars(
        select(ChartOfAccount).where(ChartOfAccount.code == "1020")
    ).one().is_active = False
    bank.session.flush()
    refused(
        "invalid_gl_account",
        accounts.create_bank_account,
        bank.session,
        bank.harriet,
        _account_data(bank, code="BA-UK-GBP-02", gl_account_code="1020"),
    )


def test_update_bank_account_changes_fields_but_not_code_company_or_currency(bank):
    account = ensure_bank_account(bank)
    updated = accounts.update_bank_account(
        bank.session, bank.harriet, account.id, {"name": "Renamed", "purpose": "deposit"}
    )
    assert (updated.name, updated.purpose) == ("Renamed", "deposit")
    for field, value in (("code", "BA-UK-GBP-09"), ("currency_code", "EUR"), ("company_id", 2)):
        refused(
            "immutable_field",
            accounts.update_bank_account,
            bank.session,
            bank.harriet,
            account.id,
            {field: value},
        )


def test_the_gl_account_is_locked_once_a_statement_exists(bank):
    account = ensure_bank_account(bank)
    accounts.update_bank_account(
        bank.session, bank.harriet, account.id, {"gl_account_code": "1020"}
    )
    assert bank.session.get(BankAccount, account.id).gl_account_id is not None
    statements.import_bank_statement(bank.session, bank.harriet, _small(bank, account))
    refused(
        "gl_account_locked",
        accounts.update_bank_account,
        bank.session,
        bank.harriet,
        account.id,
        {"gl_account_code": "1010"},
    )


def test_rules_validation_and_update(bank):
    account = ensure_bank_account(bank)
    rules = accounts.update_reconciliation_rules(
        bank.session,
        bank.harriet,
        account.id,
        {"date_tolerance_days": 5, "fee_keywords": " fee, Bank Charge ,fee,"},
    )
    assert rules.date_tolerance_days == 5 and rules.fee_keywords == "FEE,BANKCHARGE"
    for bad in (
        {"date_tolerance_days": 32},
        {"date_tolerance_days": -1},
        {"date_tolerance_days": True},
    ):
        refused(
            "invalid_tolerance",
            accounts.update_reconciliation_rules,
            bank.session,
            bank.harriet,
            account.id,
            bad,
        )
    refused(
        "invalid_fee_keywords",
        accounts.update_reconciliation_rules,
        bank.session,
        bank.harriet,
        account.id,
        {"fee_keywords": " , "},
    )
    refused(
        "invalid_rule_account",
        accounts.update_reconciliation_rules,
        bank.session,
        bank.harriet,
        account.id,
        {"fee_account_code": "1010"},
    )
    refused(
        "invalid_rule_account",
        accounts.update_reconciliation_rules,
        bank.session,
        bank.harriet,
        account.id,
        {"fee_account_code": "4000"},
    )
    refused(
        "invalid_rule_account",
        accounts.update_reconciliation_rules,
        bank.session,
        bank.harriet,
        account.id,
        {"suspense_account_code": "5100"},
    )
    refused(
        "rules_exist", accounts.create_reconciliation_rules, bank.session, bank.harriet, account.id
    )
    assert bank.session.scalars(select(ReconciliationRule)).all() == [rules]


@pytest.mark.parametrize(
    "overrides,code",
    [
        ({"name": ""}, "invalid_text"),
        ({"delimiter": "|"}, "invalid_mapping"),
        ({"date_format": "MM/DD/YYYY"}, "invalid_mapping"),
        ({"has_header": "yes"}, "invalid_mapping"),
        ({"col_amount": None}, "invalid_mapping"),  # neither form
        ({"col_debit": "Debit", "col_credit": "Credit"}, "invalid_mapping"),  # both forms
        ({"col_amount": None, "col_debit": "Debit"}, "invalid_mapping"),  # half of debit/credit
        ({"col_date": "Transaction ID"}, "invalid_mapping"),  # a column used twice
        ({"col_reference": None}, "invalid_text"),
    ],
)
def test_mapping_validation(bank, overrides, code):
    account = ensure_bank_account(bank)
    data = {**standard_mapping(name="Other"), **overrides}
    refused(code, accounts.create_mapping, bank.session, bank.harriet, account.id, data)


def test_mapping_without_a_header_needs_indexes_and_tab_alias_works(bank):
    account = ensure_bank_account(bank)
    refused("invalid_mapping", accounts.create_mapping, bank.session, bank.harriet, account.id,
            standard_mapping(name="Idx", has_header=False))  # fmt: skip
    mapping_row = accounts.create_mapping(
        bank.session, bank.harriet, account.id,
        standard_mapping(
            name="Idx", has_header=False, delimiter="tab",
            col_bank_txn_id="1", col_date="2", col_reference="3", col_amount="4",
        ),  # fmt: skip
    )  # fmt: skip
    assert mapping_row.delimiter == "\t" and mapping_row.col_amount == "4"


def test_debit_credit_mapping_and_mapping_names_unique_per_account(bank):
    account = ensure_bank_account(bank)
    dc = accounts.create_mapping(
        bank.session, bank.harriet, account.id,
        standard_mapping(name="DC", col_amount=None, col_debit="Debit", col_credit="Credit"),
    )  # fmt: skip
    assert dc.col_amount is None and dc.col_credit == "Credit"
    refused(
        "duplicate_name",
        accounts.create_mapping,
        bank.session,
        bank.harriet,
        account.id,
        standard_mapping(name="DC"),
    )
    updated = accounts.update_mapping(bank.session, bank.harriet, dc.id, {"delimiter": ";"})
    assert updated.delimiter == ";"
    refused(
        "duplicate_name",
        accounts.update_mapping,
        bank.session,
        bank.harriet,
        dc.id,
        {"name": bank_world.MAPPING_NAME},
    )
    refused(
        "invalid_mapping",
        accounts.update_mapping,
        bank.session,
        bank.harriet,
        dc.id,
        {"col_amount": "Amount"},
    )
    assert (
        bank.session.scalars(
            select(StatementImportMapping).where(StatementImportMapping.name == "DC")
        )
        .one()
        .delimiter
        == ";"
    )
