"""Day 9 P4 (plan D9 and Phase B adjustment 7): every approval the bar journeys and the Day 3-8 demo
flows perform falls in an approval-matrix band whose roles include the approver.

The amounts are read from the bar YAML at run time (every `expected.journals[].totals`
`dr_functional_minor` of the scenario the approval belongs to): none is typed here. The table below
lists, per approval, the document type, company, the approver (a seeded demo user, whose role
comes from the seed) and the scenario files its amounts come from; it was taken from
`tests/bar_journeys.py`, `tests/h_world.py` and `frontend/tests/e2e` (see the P4 result). The roles
are resolved from the seeded database, so a change to a user's role or to a band fails here.
"""

import json
from pathlib import Path

import access_world
import pytest
import yaml
from sqlalchemy import select

from app.demo_data.access_controls import DOCUMENT_TYPES, lower_roles
from app.engines.access.approval_matrix import find_band, roles_held, validate_approval
from app.models import ApprovalMatrix, User

seeded_template = access_world.seeded_template
seeded_readonly = access_world.seeded_readonly

BAR = Path(__file__).resolve().parents[2] / "docs" / "financial-rules" / "bar"
SCENARIOS = {
    path.stem.removeprefix("scenario-"): path for path in sorted(BAR.glob("scenario-*.yaml"))
}

# (document type, company, approver username, scenario file keys whose journal amounts apply)
INVENTORY = (
    # A: supplier invoice, payment batch approval and release.
    ("ap_invoice", "MCUK", "james.holloway", ("A",)),
    ("ap_payment_approve", "MCUK", "richard.ashworth", ("A",)),
    ("ap_payment_release", "MCUK", "harriet.lowe", ("A",)),
    # B: self-billed supplier invoice, payment batch approval and release.
    ("ap_invoice", "MCUK", "james.holloway", ("B",)),
    ("ap_payment_approve", "MCUK", "richard.ashworth", ("B",)),
    ("ap_payment_release", "MCUK", "harriet.lowe", ("B",)),
    # C: customer invoice (and the retention release invoices), receipts.
    ("ar_invoice", "MCUK", "james.holloway", ("C",)),
    ("ar_receipt", "MCUK", "richard.ashworth", ("C",)),
    # D: bank charges and suspense adjustments; the ledger side (manual journals L1..L9, G-J2).
    ("bank_adjustment", "MCUK", "richard.ashworth", ("D",)),
    ("manual_journal", "MCUK", "richard.ashworth", ("D", "G", "day2-materials-journal")),
    # E: the October revaluation (richard.ashworth in the Day 5 flow, alison.crowther on Day 9).
    ("fx_revaluation", "MCUK", "richard.ashworth", ("E",)),
    ("fx_revaluation", "MCUK", "alison.crowther", ("E",)),
    # G: the October payroll run.
    ("payroll_run", "MCUK", "richard.ashworth", ("G",)),
    # H: SC-J1 and BF-J1 supplier invoices, H-J1..H-J4 manual journals, H-J5 suspense clearance.
    ("ap_invoice", "MCUK", "james.holloway", ("H",)),
    ("manual_journal", "MCUK", "richard.ashworth", ("H",)),
    ("suspense_clearance", "MCUK", "richard.ashworth", ("H",)),
    # K (the 2m EUR contract): milestone invoice and receipt.
    ("ar_invoice", "MCUK", "james.holloway", ("day5-eur-2m-contract",)),
    ("ar_receipt", "MCUK", "richard.ashworth", ("day5-eur-2m-contract",)),
)
# The Day 7 demo flows also finance-approve an expense claim (james.holloway, Finance Manager):
# the bar has no claim, so there is no YAML amount to read; the demo claim is far below the
# threshold and the band boundaries of that type are covered in test_approval_matrix.py.
NO_BAR_AMOUNT = {"expense_claim_finance"}


def journal_amounts(key: str) -> list[int]:
    data = yaml.safe_load(SCENARIOS[key].read_text(encoding="utf-8"))
    journals = (data.get("expected") or {}).get("journals") or []
    return [journal["totals"]["dr_functional_minor"] for journal in journals]


def row_id(row) -> str:
    return f"{row[0]}-{row[1]}-{row[2]}-{'+'.join(row[3])}"


def test_the_scenario_files_were_found_and_carry_journal_amounts():
    assert {"A", "B", "C", "D", "E", "G", "H", "day5-eur-2m-contract"} <= set(SCENARIOS)
    assert all(journal_amounts(key) for key in ("A", "B", "C", "D", "E", "G", "H"))


def test_the_inventory_covers_every_hooked_document_type_with_a_bar_approval():
    covered = {row[0] for row in INVENTORY}
    money_types = {d.code for d in DOCUMENT_TYPES if d.money}
    assert covered | NO_BAR_AMOUNT == money_types


@pytest.mark.parametrize("row", INVENTORY, ids=row_id)
def test_every_bar_approval_falls_in_a_band_that_includes_the_approver(seeded_readonly, row):
    document_type, company, username, scenarios = row
    s = seeded_readonly
    user_id = s.user_ids[username]
    company_id = s.company_ids[company]
    amounts = [amount for key in scenarios for amount in journal_amounts(key)]
    assert amounts, scenarios
    held = roles_held(s.session, user_id, company_id)
    assert held, f"{username} holds no role in {company}"
    for amount in sorted(set(amounts)):
        band = find_band(s.session, company_id, document_type, amount)
        assert band is not None, (document_type, amount)
        assert band.max_amount_minor is not None  # the lower band: today's approvers
        assert held & set(json.loads(band.approver_roles)), (username, amount)
        assert (
            validate_approval(
                s.session,
                document_type=document_type,
                company_id=company_id,
                amount_minor=amount,
                approver_user_id=user_id,
                preparer_user_id=None,
            )
            == []
        ), (document_type, username, amount)


def test_the_largest_bar_approval_is_below_every_lower_threshold(seeded_readonly):
    """Every bar journal is an MCUK (GBP) journal: its largest functional debit is under the
    MCUK lower threshold, so every bar flow stays in today's approvers' band."""
    s = seeded_readonly
    amounts = [amount for key in SCENARIOS for amount in journal_amounts(key)]
    biggest = max(amounts)
    rows = s.session.scalars(
        select(ApprovalMatrix).where(
            ApprovalMatrix.company_id == s.company_ids["MCUK"],
            ApprovalMatrix.max_amount_minor.is_not(None),
        )
    ).all()
    assert rows
    assert all(biggest <= row.max_amount_minor for row in rows)


def test_the_demo_approvers_hold_roles_from_the_seed(seeded_readonly):
    s = seeded_readonly
    for username in {row[2] for row in INVENTORY}:
        user = s.session.scalars(select(User).where(User.username == username)).one()
        assert roles_held(s.session, user.id, s.company_ids["MCUK"])


def test_the_lower_roles_of_every_document_type_include_the_demo_approver_roles():
    """The approver roles the demo flows use (FM, FC, FD, Treasury Analyst for releases) are in the
    lower-band roles of the types they approve."""
    by_code = {d.code: d for d in DOCUMENT_TYPES}
    assert "FM" in lower_roles(by_code["ap_invoice"])
    assert "FC" in lower_roles(by_code["ap_payment_approve"])
    assert "TREASURY_ANALYST" in lower_roles(by_code["ap_payment_release"])
    assert "FM" in lower_roles(by_code["ar_invoice"])
    assert "FC" in lower_roles(by_code["ar_receipt"])
    assert "FC" in lower_roles(by_code["bank_adjustment"])
    assert "FC" in lower_roles(by_code["fx_revaluation"]) and "FD" in lower_roles(
        by_code["fx_revaluation"]
    )
    assert "FC" in lower_roles(by_code["payroll_run"])
    assert "FM" in lower_roles(by_code["expense_claim_finance"])  # the Day 7 demo claim
