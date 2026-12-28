"""Day 5 P1: exchange-rate maintenance (`engines.fx.rates`), the insert-only table and the one
realised-FX formula (`engines.fx.realised`)."""

import inspect
import json
from datetime import date

import gl_world
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.engines import ap
from app.engines.errors import DocumentError
from app.engines.fx import rates
from app.engines.fx.rates import RateFilters, create_rate, list_rates, parse_rate_text
from app.engines.fx.realised import calculate_realised_fx
from app.engines.fx_rates import rate_for
from app.models import AuditLog, Currency, ExchangeRate

world_template = gl_world.world_template
world = gl_world.world


def _data(**overrides) -> dict:
    data = {
        "from_currency": "EUR",
        "to_currency": "GBP",
        "rate_date": "2026-11-02",
        "rate_type": "daily",
        "rate": "0.8700",
    }
    data.update(overrides)
    return data


def _refused(world, code: str, status: int = 422, **overrides) -> DocumentError:
    with pytest.raises(DocumentError) as caught:
        create_rate(world.session, world.preparer, _data(**overrides))
    assert (caught.value.code, caught.value.http_status) == (code, status)
    return caught.value


# --- create_rate ---------------------------------


def test_a_manual_rate_is_stored_at_four_dp_with_its_source_creator_and_audit_row(world):
    rate = create_rate(world.session, world.preparer, _data(rate="0.87", rate_type="closing"))
    world.session.commit()

    assert (rate.from_currency, rate.to_currency, rate.rate_date) == (
        "EUR",
        "GBP",
        date(2026, 11, 2),
    )
    assert rate.rate == "0.8700" and rate.rate_type == "closing"
    assert rate.source == "manual" and rate.created_by_user_id == world.preparer
    assert rate_for(world.session, "EUR", "GBP", date(2026, 11, 2)) == "0.8700"
    audit = world.session.scalars(
        select(AuditLog).where(AuditLog.action == "exchange_rate.created")
    ).one()
    assert (audit.entity_type, audit.entity_id, audit.actor_user_id) == (
        "exchange_rate",
        str(rate.id),
        world.preparer,
    )
    assert json.loads(audit.detail_json) == {
        "from_currency": "EUR",
        "to_currency": "GBP",
        "rate": "0.8700",
        "rate_date": "2026-11-02",
        "rate_type": "closing",
        "source": "manual",
    }


def test_the_rate_type_defaults_to_daily_and_a_date_object_is_accepted(world):
    data = _data(rate_date=date(2026, 11, 3))
    del data["rate_type"]
    assert create_rate(world.session, world.preparer, data).rate_type == "daily"


@pytest.mark.parametrize(
    ("text_value", "stored"),
    [
        ("1", "1.0000"),
        ("0.8", "0.8000"),
        ("0.8650", "0.8650"),
        ("10.1234", "10.1234"),
        (" 3.6725 ", "3.6725"),
    ],
)
def test_rate_text_is_normalised_to_four_dp(text_value, stored):
    assert parse_rate_text(text_value) == stored


@pytest.mark.parametrize(
    "bad",
    ["0", "0.0000", "-1", "-0.5", "+1", "1.23456", "1e2", "", "  ", "abc", "1,000.00", ".5", "5.",
     "1.2.3", "123456789.0", 0.87, 1, None, True],
)  # fmt: skip
def test_a_rate_must_be_positive_decimal_text_with_at_most_four_dp(world, bad):
    _refused(world, "invalid_rate", rate=bad)


def test_the_pair_must_be_two_existing_active_currencies_that_differ(world):
    _refused(world, "invalid_pair", to_currency="EUR")
    _refused(world, "invalid_currency", from_currency="ZZZ")
    _refused(world, "invalid_currency", to_currency=None)
    world.session.get(Currency, "USD").is_active = False
    world.session.commit()
    error = _refused(world, "invalid_currency", from_currency="USD")
    assert "not active" in error.message


def test_date_type_and_user_are_validated(world):
    _refused(world, "invalid_date", rate_date="02/11/2026")
    _refused(world, "invalid_date", rate_date=None)
    _refused(world, "invalid_rate_type", rate_type="spot")
    with pytest.raises(DocumentError) as caught:
        create_rate(world.session, 99999, _data())
    assert caught.value.code == "unknown_user"
    assert world.session.scalars(select(ExchangeRate)).first() is None  # nothing was written


def test_a_second_rate_for_the_same_pair_and_date_is_409_rate_exists(world):
    first = create_rate(world.session, world.preparer, _data())
    world.session.commit()
    for overrides in ({}, {"rate": "0.9000"}, {"rate_type": "closing"}):
        error = _refused(world, "rate_exists", 409, **overrides)
        assert error.extra["existing_rate_id"] == first.id
        assert error.extra["rate_date"] == "2026-11-02"
    assert len(world.session.scalars(select(ExchangeRate)).all()) == 1


def test_the_inverse_pair_is_a_separate_rate_and_is_never_derived(world):
    create_rate(world.session, world.preparer, _data())
    world.session.commit()
    with pytest.raises(DocumentError) as caught:
        rate_for(world.session, "GBP", "EUR", date(2026, 11, 2))  # no inverse derivation
    assert caught.value.code == "rate_not_found"
    inverse = create_rate(
        world.session, world.preparer, _data(from_currency="GBP", to_currency="EUR", rate="1.1494")
    )
    assert inverse.rate == "1.1494"


def test_lookup_stays_exact_date_only(world):
    create_rate(world.session, world.preparer, _data())
    world.session.commit()
    for day in (date(2026, 11, 1), date(2026, 11, 3)):
        with pytest.raises(DocumentError) as caught:
            rate_for(world.session, "EUR", "GBP", day)
        assert caught.value.code == "rate_not_found" and day.isoformat() in caught.value.message


# --- the table is insert-only ---------------------------------


def test_the_database_refuses_to_update_or_delete_a_rate(world):
    rate = create_rate(world.session, world.preparer, _data())
    world.session.commit()
    for sql, message in (
        ("UPDATE exchange_rates SET rate = '0.9999' WHERE id = :id", "update refused"),
        ("UPDATE exchange_rates SET source = 'manual' WHERE id = :id", "update refused"),
        ("DELETE FROM exchange_rates WHERE id = :id", "delete refused"),
        ("DELETE FROM exchange_rates", "delete refused"),
    ):
        with pytest.raises(DBAPIError) as caught:
            with world.session.begin_nested():
                world.session.execute(text(sql), {"id": rate.id})
        assert f"exchange rates are insert-only: {message}" in str(caught.value.orig)
    assert world.session.get(ExchangeRate, rate.id).rate == "0.8700"


def test_there_is_no_edit_or_delete_function_in_the_engine():
    public = {name for name, value in vars(rates).items() if inspect.isfunction(value)}
    assert not {name for name in public if name.startswith(("update", "delete", "edit", "remove"))}
    assert {"create_rate", "list_rates"} <= public


# --- list_rates ---------------------------------


@pytest.fixture
def listed(world):
    rows = [
        ("EUR", "GBP", "2026-11-02", "daily", "0.8700"),
        ("EUR", "GBP", "2026-11-03", "closing", "0.8710"),
        ("EUR", "GBP", "2026-11-04", "daily", "0.8720"),
        ("USD", "GBP", "2026-11-03", "daily", "0.7900"),
    ]
    for from_currency, to_currency, day, rate_type, rate in rows:
        create_rate(
            world.session,
            world.preparer,
            _data(
                from_currency=from_currency,
                to_currency=to_currency,
                rate_date=day,
                rate_type=rate_type,
                rate=rate,
            ),
        )
    # a synthetic row, as the seed inserts them
    world.session.add(
        ExchangeRate(
            from_currency="EUR",
            to_currency="USD",
            rate_date=date(2026, 11, 3),
            rate="1.1000",
            source="synthetic_demo",
        )
    )
    world.session.commit()
    return world


def _dates(page):
    return [(r.from_currency, r.to_currency, r.rate_date.isoformat()) for r in page.items]


def test_rates_are_listed_newest_first_with_a_total(listed):
    page = list_rates(listed.session)
    assert page.total == 5
    assert [r.rate_date.isoformat() for r in page.items] == [
        "2026-11-04",
        "2026-11-03",
        "2026-11-03",
        "2026-11-03",
        "2026-11-02",
    ]


def test_rates_filter_by_pair_range_type_and_source(listed):
    assert _dates(list_rates(listed.session, RateFilters(from_currency="USD"))) == [
        ("USD", "GBP", "2026-11-03")
    ]
    assert list_rates(listed.session, RateFilters(to_currency="USD")).total == 1
    assert list_rates(listed.session, RateFilters(date_from=date(2026, 11, 3))).total == 4
    assert list_rates(listed.session, RateFilters(date_to=date(2026, 11, 2))).total == 1
    both = list_rates(
        listed.session, RateFilters(date_from=date(2026, 11, 3), date_to=date(2026, 11, 3))
    )
    assert both.total == 3
    assert list_rates(listed.session, RateFilters(rate_type="closing")).total == 1
    assert list_rates(listed.session, RateFilters(source="manual")).total == 4
    assert list_rates(listed.session, RateFilters(source="synthetic_demo")).total == 1
    assert list_rates(listed.session, RateFilters(source="synthetic_bar")).total == 0
    combined = list_rates(
        listed.session, RateFilters(from_currency="EUR", to_currency="GBP", rate_type="daily")
    )
    assert [r.rate for r in combined.items] == ["0.8720", "0.8700"]


def test_paging_keeps_the_total(listed):
    page = list_rates(listed.session, limit=2, offset=1)
    assert page.total == 5 and len(page.items) == 2
    assert list_rates(listed.session, limit=2, offset=4).items[0].rate_date == date(2026, 11, 2)


@pytest.mark.parametrize(
    ("filters", "code"),
    [
        (RateFilters(rate_type="spot"), "invalid_filter"),
        (RateFilters(source="ecb"), "invalid_filter"),
        (RateFilters(date_from=date(2026, 11, 5), date_to=date(2026, 11, 1)), "invalid_range"),
    ],
)
def test_bad_filters_are_refused(world, filters, code):
    with pytest.raises(DocumentError) as caught:
        list_rates(world.session, filters)
    assert caught.value.code == code


@pytest.mark.parametrize(("limit", "offset"), [(0, 0), (1001, 0), (10, -1)])
def test_bad_paging_is_refused(world, limit, offset):
    with pytest.raises(DocumentError) as caught:
        list_rates(world.session, limit=limit, offset=offset)
    assert caught.value.code == "invalid_page"


# --- realised FX formula ---------------------------------


@pytest.mark.parametrize(
    ("carrying", "settled", "kind", "expected"),
    [
        (100, 110, "asset", 10),  # received more functional than carried: gain
        (110, 100, "asset", -10),
        (100, 90, "liability", 10),  # paid less than carried: gain
        (90, 100, "liability", -10),
        (500, 500, "asset", 0),
        (500, 500, "liability", 0),
    ],
)
def test_realised_fx_signs(carrying, settled, kind, expected):
    assert calculate_realised_fx(carrying, settled, kind) == expected


@pytest.mark.parametrize("kind", ["equity", "", "Asset", None])
def test_an_unknown_kind_is_refused(kind):
    with pytest.raises(ValueError, match="kind must be"):
        calculate_realised_fx(1, 1, kind)


def test_ap_and_ar_use_the_one_formula_with_no_second_copy():
    from app.engines.ap import payments as ap_payments
    from app.engines.ar import receipts as ar_receipts

    assert ap_payments.calculate_realised_fx is calculate_realised_fx
    assert ap.calculate_realised_fx is calculate_realised_fx
    assert "def calculate_realised_fx" not in inspect.getsource(ap_payments)
    assert ar_receipts.fx_realised is calculate_realised_fx
    assert ar_receipts.calculate_realised_fx(1_000, 1_100) == 100
    assert ar_receipts.calculate_realised_fx(1_000, 900) == -100
