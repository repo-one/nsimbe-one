"""Day 8 AC10 on H's isolated world: exported and packed figures equal the bar.

`h_world.h_statement_template` is H's statement-date posted set built through the app. The CSV
exports, the KPIs and the management accounts pack (and its ZIP) are read here against
`scenario-H.yaml`; line labels map to app line codes through P2's maps in `test_d8_bar_h` (labels
and codes only, never figures); every figure is read from the YAML at run time.
"""

import csv
import io
import zipfile
from decimal import ROUND_HALF_UP, Decimal

import api_factories
import h_world
import pytest
from sqlalchemy import select
from test_d8_bar_h import (
    BS_CODES,
    CF_CODES,
    END,
    EXPECTED,
    PL_CODES,
    START,
    TB,
    yaml_lines,
)

from app.engines.reporting import export, kpis, pack
from app.models import JournalHeader

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d4_recon_template = api_factories.d4_recon_template
d4_adjusted_template = api_factories.d4_adjusted_template
d4_closed_template = api_factories.d4_closed_template
d6_matched_template = api_factories.d6_matched_template
d7_ledger_template = api_factories.d7_ledger_template
h_shared_template = h_world.h_shared_template
h_before_template = h_world.h_before_template
h_statement_template = h_world.h_statement_template

PREPARER, ISSUER = "james.holloway", "alison.crowther"


@pytest.fixture(scope="module")
def hw(h_statement_template, tmp_path_factory):
    env = api_factories.open_env(h_statement_template, tmp_path_factory.mktemp("h_export_env"))
    session = env.session()
    yield env, session
    session.close()
    api_factories.close_env(env)


def rows_of(result) -> list[dict]:
    return list(csv.DictReader(io.StringIO(result.content.decode("utf-8"))))


def export_h(hw, kind, **params):
    env, session = hw
    return export.export_report(
        session, env.user_ids[ISSUER], kind, env.company_ids["MCUK"], **params
    )


def test_exported_profit_and_loss_equals_the_yaml_in_amount_and_order(hw):
    rows = rows_of(export_h(hw, "profit-and-loss", date_from=START, date_to=END))
    want = yaml_lines(EXPECTED["profit_and_loss"], PL_CODES)
    shown = [(r["line_code"], int(r["amount_minor"])) for r in rows]
    assert [x for x in shown if x[0] in dict(want)] == want
    assert all(amount == 0 for code, amount in shown if code not in dict(want))
    for row in rows:  # October is the whole financial year to date here
        assert row["ytd_minor"] == row["amount_minor"]


def test_exported_balance_sheet_equals_the_yaml(hw):
    rows = rows_of(export_h(hw, "balance-sheet", as_at=END))
    want = yaml_lines(EXPECTED["balance_sheet"], BS_CODES)
    shown = [(r["line_code"], int(r["amount_minor"])) for r in rows]
    assert [x for x in shown if x[0] in dict(want)] == want
    assert all(amount == 0 for code, amount in shown if code not in dict(want))


def test_exported_cash_flow_equals_the_yaml(hw):
    rows = rows_of(export_h(hw, "cash-flow", date_from=START, date_to=END))
    want = yaml_lines(EXPECTED["cash_flow"], CF_CODES)
    shown = [(r["line_code"], int(r["amount_minor"])) for r in rows]
    assert [x for x in shown if x[0] in dict(want)] == want
    assert all(amount == 0 for code, amount in shown if code not in dict(want))


def test_exported_trial_balance_equals_the_yaml(hw):
    rows = rows_of(export_h(hw, "trial-balance", date_from=START, date_to=END))
    total = rows[-1]
    shown = {
        r["account_code"]: (int(r["closing_debit_minor"]), int(r["closing_credit_minor"]))
        for r in rows[:-1]
        if (int(r["closing_debit_minor"]), int(r["closing_credit_minor"])) != (0, 0)
    }
    assert shown == {r["account"]: (r["dr_minor"], r["cr_minor"]) for r in TB["rows"]}
    assert int(total["closing_debit_minor"]) == TB["totals"]["dr_minor"]
    assert int(total["closing_credit_minor"]) == TB["totals"]["cr_minor"]


def test_kpis_come_from_the_yaml_statements(hw):
    env, session = hw
    result = kpis.generate_kpis(session, env.company_ids["MCUK"], "2026-10")
    k = {x["code"]: x for x in result["kpis"]}
    pl = dict(yaml_lines(EXPECTED["profit_and_loss"], PL_CODES))
    bs = dict(yaml_lines(EXPECTED["balance_sheet"], BS_CODES))

    def pct(num: int, den: int) -> str:
        return str((Decimal(num) * 100 / Decimal(den)).quantize(Decimal("0.01"), ROUND_HALF_UP))

    assert k["revenue"]["month"] == pl["acct_4000"] == k["revenue"]["ytd"]
    assert k["gross_margin_pct"]["month"] == pct(pl["gross_profit"], pl["acct_4000"])
    assert k["operating_margin_pct"]["month"] == pct(pl["operating_profit"], pl["acct_4000"])
    assert k["cash"]["month"] == bs["cash_at_bank"]
    assert k["net_current_assets"]["month"] == bs["current_assets"] + bs["current_liabilities"]
    assert result["integrity_ok"] is True


def test_the_october_pack_and_its_zip_equal_the_bar_and_post_nothing(hw):
    env, session = hw
    company = env.company_ids["MCUK"]
    journals = len(session.scalars(select(JournalHeader.id)).all())
    row = pack.create_pack(session, env.user_ids[PREPARER], company, "2026-10")
    pack.submit_pack(session, env.user_ids[PREPARER], row.id)
    pack.issue_pack(session, env.user_ids[ISSUER], row.id)
    assert row.status == "issued" and row.issued_fingerprint
    composed = pack.open_pack(session, row.id)
    assert composed["integrity"]["ok"] is True
    assert composed["ledger_change"]["changed"] is False
    sections = composed["sections"]
    got = {x["code"]: x["amount_minor"] for x in sections["profit_and_loss"]["data"]["lines"]}
    for code, amount in yaml_lines(EXPECTED["profit_and_loss"], PL_CODES):
        assert got[code] == amount, code
    got_bs = {x["code"]: x["amount_minor"] for x in sections["balance_sheet"]["data"]["lines"]}
    for code, amount in yaml_lines(EXPECTED["balance_sheet"], BS_CODES):
        assert got_bs[code] == amount, code
    got_cf = {x["code"]: x["amount_minor"] for x in sections["cash_flow"]["data"]["lines"]}
    for code, amount in yaml_lines(EXPECTED["cash_flow"], CF_CODES):
        assert got_cf[code] == amount, code
    assert (
        sections["trial_balance"]["data"]["closing_debit_total_minor"] == TB["totals"]["dr_minor"]
    )
    assert sections["budget_variance"]["data"] is None  # no budget in this world: said, not faked
    archive = zipfile.ZipFile(
        io.BytesIO(export.export_pack_zip(session, env.user_ids[ISSUER], row.id).content)
    )
    pl_rows = list(csv.DictReader(io.StringIO(archive.read("02-profit-and-loss.csv").decode())))
    zipped = {r["line_code"]: int(r["amount_minor"]) for r in pl_rows}
    for code, amount in yaml_lines(EXPECTED["profit_and_loss"], PL_CODES):
        assert zipped[code] == amount, code
    assert len(session.scalars(select(JournalHeader.id)).all()) == journals
