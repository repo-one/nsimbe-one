from decimal import Decimal

import pytest

from app.engines.ledger.money import convert_half_up, format_minor, format_rate, parse_rate


def test_exact_half_rounds_away_from_zero_not_to_even():
    # 7,001,289 x 0.5000 = 3,500,644.5 minor units: the CONVENTIONS s.3 shape (35,006.445 ->
    # 35,006.45). Banker's rounding would give 3,500,644.
    assert convert_half_up(7_001_289, "0.5000") == 3_500_645


@pytest.mark.parametrize(
    ("minor", "rate", "expected"),
    [
        (5, "0.1000", 1),  # 0.5 -> 1
        (4, "0.1250", 1),  # 0.5 -> 1
        (3, "0.1500", 0),  # 0.45 -> 0
        (15, "0.1000", 2),  # 1.5 -> 2
        (25, "0.1000", 3),  # 2.5 -> 3 (banker's would give 2)
        (10_000_000, "1.0000", 10_000_000),
        (123_456, "0.8650", 106_789),  # 106,789.44 -> 106,789
        (123_457, "0.8650", 106_790),  # 106,790.305 -> 106,790
    ],
)
def test_half_up_cases(minor, rate, expected):
    assert convert_half_up(minor, rate) == expected


def test_negative_amounts_round_on_absolute_value_and_keep_sign():
    assert convert_half_up(-25, "0.1000") == -3
    assert convert_half_up(-7_001_289, "0.5000") == -3_500_645
    assert convert_half_up(-4, "0.1250") == -1


def test_zero_converts_to_zero():
    assert convert_half_up(0, "0.8650") == 0


def test_result_is_an_int_and_never_a_float():
    assert type(convert_half_up(100, Decimal("1.0000"))) is int


def test_float_rate_is_refused():
    with pytest.raises(TypeError):
        convert_half_up(100, 0.865)
    with pytest.raises(TypeError):
        parse_rate(1.0)


def test_float_and_bool_amounts_are_refused():
    with pytest.raises(TypeError):
        convert_half_up(100.0, "1.0000")
    with pytest.raises(TypeError):
        convert_half_up(True, "1.0000")


def test_rate_is_normalised_to_four_places():
    assert parse_rate(Decimal("1")) == Decimal("1.0000")
    assert parse_rate("0.8650") == Decimal("0.8650")
    assert parse_rate("0.86500") == Decimal("0.8650")  # trailing zeros are not extra precision
    assert format_rate("1") == "1.0000"
    assert format_rate(" 0.865 ") == "0.8650"


@pytest.mark.parametrize("bad", ["0.86505", "0.86504", "1.00001", Decimal("0.00005"), "2.123456"])
def test_more_than_four_decimal_places_is_refused_not_rounded(bad):
    with pytest.raises(ValueError, match="more than 4 decimal places"):
        parse_rate(bad)
    with pytest.raises(ValueError, match="more than 4 decimal places"):
        convert_half_up(100, bad)


@pytest.mark.parametrize("bad", ["0", "0.0000", "-0.8650", "-1", 0, Decimal("-0.0001")])
def test_zero_and_negative_rates_are_refused(bad):
    with pytest.raises(ValueError, match="greater than zero"):
        parse_rate(bad)


@pytest.mark.parametrize("bad", ["abc", "", "NaN", "Infinity", "0", "0.00004", "-1.0000"])
def test_bad_rates_are_refused(bad):
    with pytest.raises(ValueError, match="exchange rate"):
        parse_rate(bad)


def test_large_amounts_are_exact():
    assert convert_half_up(10**13, "1.0000") == 10**13
    assert convert_half_up(10**13 - 1, "0.9999") == 9_998_999_999_999


@pytest.mark.parametrize(
    ("minor", "text"),
    [
        (10_000_000, "100,000.00"),
        (9_999_900, "99,999.00"),
        (100, "1.00"),
        (5, "0.05"),
        (0, "0.00"),
        (-5, "-0.05"),
        (-123_456_789, "-1,234,567.89"),
    ],
)
def test_format_minor(minor, text):
    assert format_minor(minor) == text


def test_format_minor_rejects_float():
    with pytest.raises(TypeError):
        format_minor(1.5)
