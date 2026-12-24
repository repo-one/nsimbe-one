from dataclasses import replace
from datetime import date

import pytest

from app.engines.ledger.validation import (
    AccountInfo,
    JournalLineInput,
    PeriodInfo,
    validate_journal,
)

COMPANY = 1
GL_DATE = date(2026, 11, 10)
OPEN = PeriodInfo("Nov 2026", "open")
ACCOUNTS = {
    "5100": AccountInfo("5100", True),
    "2160": AccountInfo("2160", True),
    "1100": AccountInfo("1100", True, "customer"),
    "2100": AccountInfo("2100", True, "supplier"),
    "1020": AccountInfo("1020", True),
    "7200": AccountInfo("7200", True),
    "9999": AccountInfo("9999", False),
}


def gbp(number, account, side, amount, **overrides) -> JournalLineInput:
    values = {
        "line_number": number,
        "account_code": account,
        "side": side,
        "currency_code": "GBP",
        "transaction_amount_minor": amount,
        "exchange_rate": "1.0000",
        "functional_amount_minor": amount,
    }
    values.update(overrides)
    return JournalLineInput(**values)


def good_lines():
    return [gbp(1, "5100", "Dr", 10_000_000), gbp(2, "2160", "Cr", 10_000_000)]


def run(lines=None, period=OPEN, accounts=ACCOUNTS, gl_date=GL_DATE, currency="GBP"):
    return validate_journal(
        company_id=COMPANY,
        functional_currency=currency,
        gl_date=gl_date,
        period=period,
        lines=good_lines() if lines is None else lines,
        accounts=accounts,
    )


def codes(result):
    return [reason.code for reason in result.reasons]


def test_a_good_journal_passes_with_totals():
    result = run()
    assert result.ok and result.reasons == ()
    assert (result.total_debit_minor, result.total_credit_minor) == (10_000_000, 10_000_000)
    assert result.imbalance_minor == 0


def test_unbalanced_reports_exact_imbalance_and_message():
    result = run([gbp(1, "5100", "Dr", 10_000_000), gbp(2, "2160", "Cr", 9_999_900)])
    assert not result.ok
    assert codes(result) == ["unbalanced"]
    assert result.imbalance_minor == 100
    assert result.reasons[0].message == (
        "Debits 100,000.00 do not equal credits 99,999.00: difference 1.00 (debits exceed credits)."
    )


def test_unbalanced_message_when_credits_exceed():
    result = run([gbp(1, "5100", "Dr", 100), gbp(2, "2160", "Cr", 250)])
    assert result.imbalance_minor == -150
    assert "difference 1.50 (credits exceed debits)" in result.reasons[0].message


def test_too_few_lines():
    assert codes(run([gbp(1, "5100", "Dr", 100)])) == ["too_few_lines", "unbalanced"]
    assert "too_few_lines" in codes(run([]))


def test_missing_debit_or_credit():
    result = run([gbp(1, "5100", "Dr", 100), gbp(2, "2160", "Dr", 100)])
    assert "missing_debit_or_credit" in codes(result)


def test_zero_amount_line():
    result = run([gbp(1, "5100", "Dr", 100), gbp(2, "2160", "Cr", 100), gbp(3, "5100", "Dr", 0)])
    assert codes(result) == ["zero_amount"]
    assert result.reasons[0].line_number == 3


def test_conversion_mismatch_on_foreign_line():
    eur = {"currency_code": "EUR", "exchange_rate": "0.8650"}
    lines = [
        gbp(1, "1020", "Dr", 1_000_000, functional_amount_minor=865_001, **eur),
        gbp(2, "2160", "Cr", 865_001),
    ]
    result = run(lines)
    assert codes(result) == ["conversion_mismatch"]
    assert "converts to 8,650.00" in result.reasons[0].message


def test_foreign_line_with_correct_conversion_passes():
    eur = {"currency_code": "EUR", "exchange_rate": "0.8650"}
    lines = [
        gbp(1, "1020", "Dr", 1_000_001, functional_amount_minor=865_001, **eur),  # 865,000.865
        gbp(2, "2160", "Cr", 865_001),
    ]
    assert run(lines).ok


def test_functional_currency_line_must_carry_unit_rate():
    lines = [
        gbp(1, "5100", "Dr", 100, exchange_rate="2.0000", functional_amount_minor=200),
        gbp(2, "2160", "Cr", 200),
    ]
    assert codes(run(lines)) == ["conversion_mismatch"]


def test_invalid_rate_text_is_a_conversion_mismatch_not_a_crash():
    lines = [gbp(1, "5100", "Dr", 100, exchange_rate="abc"), gbp(2, "2160", "Cr", 100)]
    assert "conversion_mismatch" in codes(run(lines))


def test_revaluation_line_is_exempt_from_the_conversion_check():
    lines = [
        gbp(
            1,
            "1020",
            "Dr",
            0,
            currency_code="EUR",
            exchange_rate="0.8725",
            functional_amount_minor=12_500,
        ),
        gbp(2, "7200", "Cr", 12_500),
    ]
    assert run(lines).ok


def test_currency_unbalanced_when_all_lines_share_a_foreign_currency():
    eur = {"currency_code": "EUR", "exchange_rate": "1.0000"}
    lines = [
        gbp(1, "5100", "Dr", 1_000, functional_amount_minor=1_000, **eur),
        gbp(2, "2160", "Cr", 900, functional_amount_minor=1_000, **eur),
    ]
    result = run(lines, currency="GBP")
    assert "currency_unbalanced" in codes(result)
    assert "conversion_mismatch" in codes(result)  # 900 x 1.0000 is not 1,000


def test_no_currency_check_for_mixed_currency_journals():
    lines = [
        gbp(
            1,
            "1020",
            "Dr",
            1_000,
            currency_code="EUR",
            exchange_rate="0.8650",
            functional_amount_minor=865,
        ),
        gbp(2, "2160", "Cr", 865),
    ]
    assert run(lines).ok


def test_inactive_and_unknown_accounts():
    result = run([gbp(1, "9999", "Dr", 100), gbp(2, "2160", "Cr", 100)])
    assert codes(result) == ["account_inactive"]
    result = run([gbp(1, "8888", "Dr", 100), gbp(2, "2160", "Cr", 100)])
    assert codes(result) == ["account_inactive"]
    assert "does not exist" in result.reasons[0].message


@pytest.mark.parametrize("account", ["1100", "2100"])
def test_counterparty_required_on_control_accounts(account):
    side, other = ("Dr", "Cr") if account == "1100" else ("Cr", "Dr")
    result = run([gbp(1, account, side, 100), gbp(2, "5100", other, 100)])
    assert codes(result) == ["counterparty_required"]


def test_counterparty_with_the_right_type_passes():
    lines = [
        gbp(1, "1100", "Dr", 100, counterparty_type="customer", counterparty_code="C-1"),
        gbp(2, "2100", "Cr", 100, counterparty_type="supplier", counterparty_code="S-1"),
    ]
    assert run(lines).ok


def test_counterparty_type_mismatch():
    lines = [
        gbp(1, "1100", "Dr", 100, counterparty_type="supplier", counterparty_code="S-1"),
        gbp(2, "2160", "Cr", 100),
    ]
    assert codes(run(lines)) == ["counterparty_type_mismatch"]


def test_counterparty_type_without_code_is_required_error():
    lines = [gbp(1, "1100", "Dr", 100, counterparty_type="customer"), gbp(2, "2160", "Cr", 100)]
    assert codes(run(lines)) == ["counterparty_required"]


def test_dimension_wrong_company():
    lines = good_lines()
    lines[0] = replace(lines[0], project_company_id=2)
    lines[1] = replace(lines[1], cost_centre_company_id=3)
    result = run(lines)
    assert codes(result) == ["dimension_wrong_company", "dimension_wrong_company"]
    ok_lines = [replace(good_lines()[0], project_company_id=COMPANY), good_lines()[1]]
    assert run(ok_lines).ok


@pytest.mark.parametrize(
    ("period", "code"),
    [
        (None, "period_not_found"),
        (PeriodInfo("Sep 2026", "closed"), "period_closed"),
        (PeriodInfo("Dec 2026", "future"), "period_future"),
    ],
)
def test_period_rule(period, code):
    result = run(period=period)
    assert codes(result) == [code]


def test_all_reasons_are_reported_together():
    lines = [gbp(1, "9999", "Dr", 100), gbp(2, "2160", "Cr", 50)]
    assert codes(run(lines, period=PeriodInfo("Sep 2026", "closed"))) == [
        "unbalanced",
        "account_inactive",
        "period_closed",
    ]


def test_reason_as_dict_is_code_and_message_only():
    reason = run([gbp(1, "5100", "Dr", 100), gbp(2, "2160", "Cr", 50)]).reasons[0]
    assert set(reason.as_dict()) == {"code", "message"}
