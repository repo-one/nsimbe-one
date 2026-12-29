"""Management accounts pack API (Day 8): workflow, segregation of duties, `allowed_actions` both
ways, the ledger fingerprint and the ledger-change warning, the commentary, the ZIP export.

Runs on the shared journey database (Days 2-7 walked: October 2026 has posted journals) through
HTTP. james.holloway (FM) and richard.ashworth (FC) prepare; alison.crowther (FD) and
richard.ashworth issue; the auditor reads and exports. A pack is composed live from the ledger when
opened and holds no figure.
"""

import csv
import io
import json
import zipfile

import api_factories
import pytest
from api_factories import D8Api
from sqlalchemy import func, select

from app.models import JournalHeader, ReportRun

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d4_recon_template = api_factories.d4_recon_template
d4_adjusted_template = api_factories.d4_adjusted_template
d4_closed_template = api_factories.d4_closed_template
d6_matched_template = api_factories.d6_matched_template
d7_ledger_template = api_factories.d7_ledger_template
d7_ledger_env = api_factories.d7_ledger_env

FM, FD, FC, AUDITOR = "james.holloway", "alison.crowther", "richard.ashworth", "samuel.fenwick"
LABEL_UNAUDITED = "Management information — unaudited; VAT, CIS and corporation tax out of scope"
SECTIONS = [
    "kpis",
    "profit_and_loss",
    "balance_sheet",
    "cash_flow",
    "trial_balance",
    "project_profitability",
    "budget_variance",
    "forecast",
]
START, END = "2026-10-01", "2026-10-31"


@pytest.fixture
def d8(d7_ledger_env):
    return D8Api(d7_ledger_env)


def post_october_journal(d8: D8Api, amount: int = 123456) -> int:
    """A manual accrual dated in October through the Day 2 workflow (two ledger entries)."""
    body = {
        "company_id": d8.mcuk,
        "journal_type": "accrual",
        "gl_date": "2026-10-20",
        "description": "Test accrual after the pack was issued",
        "reference": "D8-TEST",
        "lines": [
            {"account_code": "6300", "side": "Dr", "amount_minor": amount},
            {"account_code": "2150", "side": "Cr", "amount_minor": amount},
        ],
    }
    journal = d8.post(FM, "/journals", body, 201)
    d8.post(FM, f"/journals/{journal['id']}/submit")
    d8.post(FC, f"/journals/{journal['id']}/approve")
    d8.post(FC, f"/journals/{journal['id']}/post")
    return journal["id"]


def journal_count(d8: D8Api) -> int:
    with d8.env.session() as db:
        return db.scalar(select(func.count(JournalHeader.id)))


def test_a_pack_is_composed_live_with_every_section_labels_and_integrity(d8):
    before = journal_count(d8)
    pack = d8.pack()
    assert pack["status"] == "draft" and pack["period"] == "2026-10"
    assert pack["prepared_by"]["full_name"] == "James Holloway"
    assert pack["section_order"] == SECTIONS and list(pack["sections"]) == SECTIONS
    assert pack["integrity"]["ok"] is True
    assert LABEL_UNAUDITED in pack["labels"]
    assert any("Not built (stated)" in label for label in pack["labels"])
    assert pack["issued_fingerprint"] is None and pack["ledger_change"]["changed"] is False
    count, max_id, sum_debit = (int(x) for x in pack["ledger_fingerprint"].split(":"))
    assert count > 0 and max_id >= count and sum_debit > 0
    # the pack's sections are the screens' own figures
    pl = d8.get(FC, "/reports/profit-and-loss", company_id=d8.mcuk, date_from=START, date_to=END)
    shown = {
        (x["code"], x["amount_minor"]) for x in pack["sections"]["profit_and_loss"]["data"]["lines"]
    }
    assert shown == {(x["code"], x["amount_minor"]) for x in pl["lines"]}
    kpis = d8.get(FC, "/reports/kpis", company_id=d8.mcuk, period="2026-10")
    assert [k["month"] for k in pack["sections"]["kpis"]["data"]["kpis"]] == [
        k["month"] for k in kpis["kpis"]
    ]
    revenue = pack["sections"]["kpis"]["data"]["kpis"][0]
    assert revenue["code"] == "revenue" and revenue["month"] == pl["lines"][0]["amount_minor"]
    # no budget or forecast exists yet: the sections say so instead of inventing figures
    assert pack["sections"]["budget_variance"]["data"] is None
    assert pack["sections"]["budget_variance"]["note"] == "No budget is attached to this pack."
    assert pack["sections"]["forecast"]["data"] is None
    assert journal_count(d8) == before  # composing a pack posts nothing


def test_a_pack_picks_up_the_approved_budget_and_forecast(d8):
    budget = d8.budget("approved")
    forecast = d8.forecast(budget, "approved")
    pack = d8.pack()
    assert pack["budget_id"] == budget["id"] and pack["forecast_version_id"] == forecast["id"]
    assert pack["sections"]["budget_variance"]["data"]["budget"]["code"] == budget["code"]
    assert pack["sections"]["forecast"]["data"]["version"]["code"] == forecast["code"]
    assert pack["integrity"]["ok"] is True
    assert any(c["code"] == "budget_variance_agrees_pl" for c in pack["integrity"]["checks"])
    # a budget that does not exist is refused
    other = d8.call(FM, "POST", "/management-accounts",
                    {"company_id": d8.mcuk, "period": "2026-11", "budget_id": 999999})  # fmt: skip
    assert other.status_code == 404


def test_one_live_pack_per_month_a_returned_pack_is_final_and_a_new_one_may_follow(d8):
    first = d8.pack()
    assert d8.err(FM, "POST", "/management-accounts",
                  {"company_id": d8.mcuk, "period": "2026-10"}, 409) == "pack_exists"  # fmt: skip
    d8.post(FM, f"/management-accounts/{first['id']}/submit")
    assert d8.err(
        FC, "POST", f"/management-accounts/{first['id']}/return", {"reason": "x"}, 422
    ) == ("invalid_reason")
    returned = d8.post(
        FC, f"/management-accounts/{first['id']}/return", {"reason": "Cash flow commentary missing"}
    )
    assert returned["status"] == "returned" and returned["return_reason"]
    assert returned["returned_by"]["full_name"] == "Richard Ashworth"
    assert returned["allowed_actions"] == ["export"]
    second = d8.pack()
    assert second["id"] != first["id"] and second["status"] == "draft"
    listed = d8.get(FM, "/management-accounts", company_id=d8.mcuk)
    assert [p["status"] for p in listed["items"]] == ["draft", "returned"]
    assert d8.err(FC, "POST", f"/management-accounts/{first['id']}/issue", None, 409) == (
        "invalid_status"
    )
    late = {"comments": [{"section": "kpis", "body": "late"}]}
    code = d8.err(FM, "PUT", f"/management-accounts/{first['id']}/comments", late, 409)
    assert code == "invalid_status"


def test_the_commentary_is_set_per_section_and_line_and_an_empty_body_removes_it(d8):
    pack = d8.pack()
    p = pack["id"]
    body = {
        "comments": [
            {"section": "kpis", "body": "Revenue is ahead of plan."},
            {"section": "profit_and_loss", "line_code": "gross_profit", "body": "Margin held."},
        ]
    }
    after = d8.ok(FM, "PUT", f"/management-accounts/{p}/comments", body)
    kpis = after["sections"]["kpis"]["comments"]
    assert [c["body"] for c in kpis] == ["Revenue is ahead of plan."]
    assert kpis[0]["author"]["full_name"] == "James Holloway" and kpis[0]["line_code"] is None
    line = after["sections"]["profit_and_loss"]["comments"][0]
    assert line["line_code"] == "gross_profit"
    replaced = d8.ok(
        FM,
        "PUT",
        f"/management-accounts/{p}/comments",
        {"comments": [{"section": "kpis", "body": "Revised wording."}]},
    )
    assert [c["body"] for c in replaced["sections"]["kpis"]["comments"]] == ["Revised wording."]
    removed = d8.ok(
        FM,
        "PUT",
        f"/management-accounts/{p}/comments",
        {"comments": [{"section": "kpis", "body": ""}]},
    )
    assert removed["sections"]["kpis"]["comments"] == []
    path = f"/management-accounts/{p}/comments"
    bad = {"comments": [{"section": "nonsense", "body": "x"}]}
    assert d8.call(FM, "PUT", path, bad).status_code == 422
    assert d8.call(FM, "PUT", path, {"comments": []}).status_code == 422
    assert d8.call(FM, "PUT", path, {"comments": [{"section": "kpis", "body": "x" * 4001}]}
                   ).status_code == 422  # fmt: skip
    assert d8.err(AUDITOR, "PUT", path, body, 403) == "forbidden"


def test_allowed_actions_equal_what_the_server_accepts_through_the_whole_workflow(d8):
    pack = d8.pack(user=FC)
    p = pack["id"]
    path = f"/management-accounts/{p}"

    def seen(user):
        return d8.get(user, path)["allowed_actions"]

    # draft: the preparers comment and submit; the director and the auditor only export
    assert seen(FC) == ["comment", "submit", "export"]
    assert seen(FM) == ["comment", "submit", "export"]
    assert seen(FD) == ["export"] and seen(AUDITOR) == ["export"]
    assert d8.err(FD, "POST", f"{path}/submit", None, 403) == "forbidden"
    assert d8.err(FC, "POST", f"{path}/issue", None, 409) == "invalid_status"  # not yet in review
    submitted = d8.post(FC, f"{path}/submit")
    assert submitted["status"] == "in_review"
    # in review: the preparer may comment and return but not issue; a second director issues
    assert seen(FC) == ["comment", "return", "export"]
    assert seen(FD) == ["issue", "return", "export"]
    assert seen(FM) == ["comment", "export"]
    assert d8.err(FM, "POST", f"{path}/issue", None, 403) == "forbidden"
    assert d8.err(FM, "POST", f"{path}/return", {"reason": "not mine"}, 403) == "forbidden"
    assert d8.err(FC, "POST", f"{path}/submit", None, 409) == "invalid_status"
    # segregation of duties: the preparer cannot issue the pack, even holding the issue permission
    assert d8.err(FC, "POST", f"{path}/issue", None, 403) == "segregation_of_duties"
    assert d8.get(FD, path)["status"] == "in_review"
    issued = d8.post(FD, f"{path}/issue")
    assert issued["status"] == "issued" and issued["issued_by"]["full_name"] == "Alison Crowther"
    # issued: frozen; export remains
    for user in (FC, FM, FD, AUDITOR):
        assert seen(user) == ["export"], user
    body = {"comments": [{"section": "kpis", "body": "too late"}]}
    assert d8.err(FC, "PUT", f"{path}/comments", body, 409) == "invalid_status"
    assert d8.err(FD, "POST", f"{path}/return", {"reason": "Too late to return"}, 409) == (
        "invalid_status"
    )
    assert d8.err(FD, "POST", f"{path}/issue", None, 409) == "invalid_status"


def test_issuing_stores_the_fingerprint_and_a_run_and_a_later_ledger_change_is_warned(d8):
    pack = d8.pack()
    p = pack["id"]
    d8.post(FM, f"/management-accounts/{p}/submit")
    issued = d8.post(FD, f"/management-accounts/{p}/issue")
    assert issued["issued_fingerprint"] == issued["ledger_fingerprint"]
    assert issued["ledger_change"] == {"changed": False, "entries_added": 0, "message": None}
    runs = d8.get(FD, "/exports", company_id=d8.mcuk)["items"]
    issue_run = next(r for r in runs if r["management_account_id"] == p)
    assert issue_run["format"] == "screen" and issue_run["kind"] == "management-accounts"
    assert issue_run["ledger_fingerprint"] == issued["issued_fingerprint"]
    assert issue_run["parameters"]["event"] == "issued"
    figure = issued["sections"]["profit_and_loss"]["data"]["lines"]
    # the ledger changes after issue: two entries dated inside the pack's month
    post_october_journal(d8)
    again = d8.get(FD, f"/management-accounts/{p}")
    assert again["status"] == "issued"
    assert again["issued_fingerprint"] == issued["issued_fingerprint"]
    assert again["ledger_fingerprint"] != issued["ledger_fingerprint"]
    assert again["ledger_change"]["changed"] is True
    assert again["ledger_change"]["entries_added"] == 2
    assert again["ledger_change"]["message"] == (
        "the ledger has changed since this pack was issued (2 entries)"
    )
    # the pack is composed live, so its figures follow the ledger (nothing was stored)
    changed = again["sections"]["profit_and_loss"]["data"]["lines"]
    assert changed != figure
    # the warning is also in the ZIP's README
    response = d8.call(AUDITOR, "GET", f"/management-accounts/{p}/export", None, format="zip")
    readme = zipfile.ZipFile(io.BytesIO(response.content)).read("README.txt").decode()
    assert "the ledger has changed since this pack was issued (2 entries)" in readme


def test_the_pack_zip_has_a_csv_per_section_a_readme_and_a_manifest_and_logs_a_run(d8):
    budget = d8.budget("approved")
    d8.forecast(budget, "approved")
    pack = d8.pack()
    p = pack["id"]
    d8.ok(FM, "PUT", f"/management-accounts/{p}/comments",
          {"comments": [{"section": "kpis", "body": "Commentary for the ZIP."}]})  # fmt: skip
    response = d8.call(AUDITOR, "GET", f"/management-accounts/{p}/export", None, format="zip")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"] == (
        'attachment; filename="MCUK_management-accounts_2026-10.zip"'
    )
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert archive.testzip() is None
    names = archive.namelist()
    assert names == [
        "01-kpis.csv", "02-profit-and-loss.csv", "03-balance-sheet.csv", "04-cash-flow.csv",
        "05-trial-balance.csv", "06-project-profitability.csv", "07-budget-variance.csv",
        "08-forecast.csv", "README.txt", "manifest.json",
    ]  # fmt: skip
    readme = archive.read("README.txt").decode()
    assert LABEL_UNAUDITED in readme and "Commentary for the ZIP." in readme
    manifest = json.loads(archive.read("manifest.json"))
    assert manifest["pack_id"] == p and manifest["company"] == "MCUK"
    assert [f["name"] for f in manifest["files"]] == names[:-1]
    # the P&L CSV equals the API's P&L
    csv_text = archive.read("02-profit-and-loss.csv").decode()
    pl = d8.get(
        AUDITOR, "/reports/profit-and-loss", company_id=d8.mcuk, date_from=START, date_to=END
    )
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    amounts = {row["line_code"]: row["amount_minor"] for row in rows}
    assert amounts == {line["code"]: str(line["amount_minor"]) for line in pl["lines"]}
    run = d8.get(AUDITOR, "/exports", company_id=d8.mcuk)["items"][0]
    assert run["format"] == "zip" and run["management_account_id"] == p
    assert run["generated_by"]["full_name"] == "Samuel Fenwick"
    # report runs hold no figures (plan D4)
    with d8.env.session() as db:
        stored = db.scalars(select(ReportRun)).all()
        assert stored and all("amount" not in r.parameters for r in stored)


def test_a_pack_is_audited_at_every_step(d8):
    from app.models import AuditLog

    pack = d8.pack()
    d8.ok(FM, "PUT", f"/management-accounts/{pack['id']}/comments",
          {"comments": [{"section": "kpis", "body": "x"}]})  # fmt: skip
    d8.post(FM, f"/management-accounts/{pack['id']}/submit")
    d8.post(FD, f"/management-accounts/{pack['id']}/issue")
    d8.call(AUDITOR, "GET", f"/management-accounts/{pack['id']}/export", None, format="zip")
    with d8.env.session() as db:
        log = list(db.scalars(select(AuditLog.action).order_by(AuditLog.id)))
    for action in (
        "management_account.created",
        "management_account.comments_set",
        "management_account.submitted",
        "management_account.issued",
        "report_run.exported",
    ):
        assert action in log, action
