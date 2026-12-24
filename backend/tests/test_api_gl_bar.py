"""BAR ACCEPTANCE THROUGH THE API: every expected figure is read from the frozen bar YAML."""

from pathlib import Path

import api_factories
import pytest
import yaml

API = "/api/v1"
BAR = Path(__file__).resolve().parents[2] / "docs" / "financial-rules" / "bar"
SCENARIO = yaml.safe_load(
    (BAR / "scenario-day2-materials-journal.yaml").read_text(encoding="utf-8")
)
EXPECTED = SCENARIO["expected"]
JOURNALS = {journal["id"]: journal for journal in EXPECTED["journals"]}
MJ1 = JOURNALS["MJ-UK-2026-11-0001"]
MJ2 = JOURNALS["MJ-UK-2026-11-0002"]
FIGURES = EXPECTED["figures"]
JOURNAL_TYPE = SCENARIO["inputs"]["journal"]["type"].split("type")[1].strip().lower()
ENTITY = SCENARIO["entity"]
PROJECT = SCENARIO["inputs"]["journal"]["project"]

gl_template = api_factories.gl_template
gl_env = api_factories.gl_env


def _payload(env, spec: dict, description: str) -> dict:
    lines = []
    for line in spec["lines"]:
        dimensions = line["dimensions"]
        item = {
            "account_code": line["account"],
            "side": line["side"],
            "amount_minor": line["txn_amount_minor"],
            "currency_code": line["txn_currency"],
        }
        if "project" in dimensions:
            item["project_code"] = dimensions["project"]
        if "grn" in dimensions:
            item["reference"] = dimensions["grn"]
        lines.append(item)
    return {
        "company_id": env.company_ids[ENTITY],
        "journal_type": JOURNAL_TYPE,
        "gl_date": spec["gl_date"],
        "description": description,
        "lines": lines,
    }


@pytest.fixture
def bar(gl_env):
    """Run the whole scenario through the API once; return every response worth asserting on."""
    preparer = gl_env.client("hannah.doyle")
    approver = gl_env.client("richard.ashworth")
    company = gl_env.company_ids[ENTITY]
    tb_url = f"{API}/trial-balance?company_id={company}&as_at={MJ1['gl_date']}"
    run = {"preparer": preparer, "approver": approver, "company": company}

    run["tb_empty"] = approver.get(tb_url)

    created = preparer.post(f"{API}/journals", json=_payload(gl_env, MJ1, MJ1["description"]))
    assert created.status_code == 201, created.text
    run["created"] = created.json()
    journal_id = created.json()["id"]
    run["submitted"] = preparer.post(f"{API}/journals/{journal_id}/submit")
    run["approver_view"] = approver.get(f"{API}/journals/{journal_id}")
    run["preparer_view"] = preparer.get(f"{API}/journals/{journal_id}")
    run["approved"] = approver.post(f"{API}/journals/{journal_id}/approve")
    run["posted"] = approver.post(f"{API}/journals/{journal_id}/post")
    run["journal"] = approver.get(f"{API}/journals/{journal_id}")
    run["tb"] = approver.get(tb_url)

    second = preparer.post(f"{API}/journals", json=_payload(gl_env, MJ2, MJ2["description"]))
    assert second.status_code == 201, second.text
    run["rejection"] = preparer.post(f"{API}/journals/{second.json()['id']}/submit")
    run["tb_after"] = approver.get(tb_url)
    run["ledger_2160"] = approver.get(f"{API}/ledger?company_id={company}&account_code=2160")
    run["ledger_5100"] = approver.get(f"{API}/ledger?company_id={company}&account_code=5100")
    run["list"] = approver.get(f"{API}/journals?company_id={company}")
    return run


def test_ledger_starts_empty(bar):
    body = bar["tb_empty"].json()
    assert bar["tb_empty"].status_code == 200
    assert body["rows"] == []
    assert body["total_debit_minor"] == body["total_credit_minor"] == 0


def test_mj_0001_goes_draft_to_pending_to_approved_to_posted(bar):
    assert bar["created"]["status"] == "draft"
    assert bar["created"]["journal_number"] is None
    assert bar["created"]["display_number"] == f"Draft D-{bar['created']['id']}"
    submitted = bar["submitted"].json()
    assert bar["submitted"].status_code == 200
    assert submitted["status"] == "pending_approval"
    assert submitted["journal_number"] == MJ1["id"]
    assert bar["approved"].status_code == 200
    assert bar["approved"].json()["status"] == "approved"
    assert bar["posted"].status_code == 200
    assert bar["posted"].json()["status"] == MJ1["status"].lower()


def test_mj_0001_header_totals_and_lines_equal_the_bar(bar):
    journal = bar["journal"].json()
    assert journal["journal_number"] == MJ1["id"]
    assert journal["display_number"] == MJ1["id"]
    assert journal["status"] == MJ1["status"].lower()
    assert journal["gl_date"] == MJ1["gl_date"]
    assert journal["description"] == MJ1["description"]
    assert journal["total_debit_minor"] == MJ1["totals"]["dr_functional_minor"]
    assert journal["total_credit_minor"] == MJ1["totals"]["cr_functional_minor"]
    assert journal["imbalance_minor"] == 0
    assert journal["currency_code"] == SCENARIO["functional_currency"]
    assert len(journal["lines"]) == len(MJ1["lines"])
    for actual, expected in zip(journal["lines"], MJ1["lines"], strict=True):
        dimensions = expected["dimensions"]
        assert actual["line_number"] == expected["line"]
        assert actual["account"]["code"] == expected["account"]
        assert actual["side"] == expected["side"]
        assert actual["currency_code"] == expected["txn_currency"]
        assert actual["transaction_amount_minor"] == expected["txn_amount_minor"]
        assert actual["exchange_rate"] == expected["rate"]
        assert actual["functional_amount_minor"] == expected["functional_amount_minor"]
        assert (actual["project"] or {}).get("code") == dimensions.get("project")
        assert actual["reference"] == dimensions.get("grn")
    assert PROJECT in {line["project"]["code"] for line in journal["lines"] if line["project"]}
    assert journal["prepared_by"]["id"] != journal["approved_by"]["id"]
    assert journal["posted_by"] is not None


def test_workflow_actions_follow_the_caller(bar):
    approver_actions = bar["approver_view"].json()["allowed_actions"]
    preparer_actions = bar["preparer_view"].json()["allowed_actions"]
    assert set(approver_actions) == {"approve", "reject"}
    assert preparer_actions == []


def test_trial_balance_equals_the_bar_exactly(bar):
    body = bar["tb"].json()
    assert bar["tb"].status_code == 200
    expected = {
        row["account"]: (row["dr_minor"], row["cr_minor"]) for row in EXPECTED["trial_balance"]
    }
    actual = {row["code"]: (row["debit_minor"], row["credit_minor"]) for row in body["rows"]}
    assert actual == expected
    assert len(body["rows"]) == len(EXPECTED["trial_balance"])
    assert body["total_debit_minor"] == FIGURES["tb_totals_dr_eq_cr_minor"]
    assert body["total_credit_minor"] == FIGURES["tb_totals_dr_eq_cr_minor"]
    assert body["total_debit_minor"] == sum(dr for dr, _ in expected.values())
    assert body["is_balanced"] is True
    assert body["currency_code"] == SCENARIO["functional_currency"]
    assert body["as_at"] == MJ1["gl_date"]
    assert actual["5100"][0] == FIGURES["tb_5100_dr_minor"]
    assert actual["2160"][1] == FIGURES["tb_2160_cr_minor"]


def test_mj_0002_is_rejected_for_the_exact_imbalance(bar):
    response = bar["rejection"]
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "journal_rejected"
    assert detail["imbalance_minor"] == FIGURES["mj_0002_imbalance_dr_minus_cr_minor"]
    assert any(reason["code"] == "unbalanced" for reason in detail["reasons"])
    journal = detail["journal"]
    assert journal["status"] == MJ2["status"].lower()
    assert journal["journal_number"] == MJ2["id"]
    assert journal["rejection_source"] == "validation"
    assert journal["total_debit_minor"] == MJ2["totals"]["dr_functional_minor"]
    assert journal["total_credit_minor"] == MJ2["totals"]["cr_functional_minor"]
    assert journal["imbalance_minor"] == FIGURES["mj_0002_imbalance_dr_minus_cr_minor"]
    assert [line["functional_amount_minor"] for line in journal["lines"]] == [
        line["functional_amount_minor"] for line in MJ2["lines"]
    ]
    assert journal["allowed_actions"] == []
    # the rejection was recorded, not rolled back
    stored = bar["preparer"].get(f"{API}/journals/{journal['id']}").json()
    assert stored["status"] == "rejected"
    assert stored["rejection_reasons"] == journal["rejection_reasons"]


def test_rejected_journal_never_reaches_the_ledger(bar):
    assert bar["tb_after"].json() == bar["tb"].json()
    assert FIGURES["mj_0002_ledger_impact_minor"] == 0
    for key in ("ledger_2160", "ledger_5100"):
        assert bar[key].status_code == 200
        body = bar[key].json()
        assert {entry["journal_number"] for entry in body["entries"]} == {MJ1["id"]}
        assert len(body["entries"]) == 1
        assert body["opening_balance_minor"] == 0
    ledger_2160 = bar["ledger_2160"].json()
    assert ledger_2160["entries"][0]["credit_minor"] == FIGURES["tb_2160_cr_minor"]
    assert ledger_2160["closing_balance_minor"] == -FIGURES["tb_2160_cr_minor"]
    assert bar["ledger_5100"].json()["closing_balance_minor"] == FIGURES["tb_5100_dr_minor"]
    journals = bar["list"].json()
    assert {j["journal_number"]: j["status"] for j in journals} == {
        MJ1["id"]: "posted",
        MJ2["id"]: "rejected",
    }
