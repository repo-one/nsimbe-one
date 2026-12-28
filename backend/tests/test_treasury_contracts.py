"""Day 5 P4: the contract register, milestone linking, listing and refusals (AC9, AC15)."""

from datetime import date

import ap_world
import gl_world
import pytest
import treasury_world as tw
from sqlalchemy import select

from app.engines.errors import DocumentError
from app.engines.treasury import (
    contract_fx_summary,
    create_contract,
    get_contract,
    link_milestone_invoice,
    list_contracts,
    list_milestones,
)
from app.models import AuditLog, Currency, Customer, Project

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

HANNAH = tw.CONTRACT_USER
INVOICE_DAY = date.fromisoformat(tw.spec()["inputs"]["m1_invoice"]["gl_date"])  # a day with a rate


def _refused(ap, code, **overrides):
    with pytest.raises(DocumentError) as raised:
        create_contract(ap.session, ap.u(HANNAH), tw.contract_data(ap, **overrides))
    assert raised.value.code == code, raised.value.message
    return raised.value


def _milestones(ap, **changes):
    items = tw.contract_data(ap)["milestones"]
    return [{**item, **changes.get(item["code"], {})} for item in items]


# --- register -----------------------------------------------------------------------------------


def test_create_stores_the_looked_up_signing_rate_and_audits(ap):
    contract = tw.register_contract(ap)
    assert contract.signing_rate == tw.rate_on(contract.signed_on)
    assert contract.created_by_user_id == ap.u(HANNAH)
    audit = ap.session.scalars(select(AuditLog).where(AuditLog.entity_type == "contract")).one()
    assert audit.action == "contract.created" and audit.actor_user_id == ap.u(HANNAH)
    assert audit.company_id == ap.mcuk and audit.entity_id == str(contract.id)


def test_a_functional_currency_contract_stores_a_unit_signing_rate(ap):
    customer = ap.session.scalars(select(Customer).where(Customer.code == "CUS-UK-TEST")).one()
    contract = tw.register_contract(
        ap,
        customer_id=customer.id,
        contract_number="CT-UK-2026-008",
        currency_code="GBP",
        signed_on="2026-10-01",  # no GBP rate row exists: the functional currency needs none
        contract_value_minor=1_000_000,
        milestones=[
            {"code": "A", "description": "All", "share_percent": "100", "amount_minor": 1_000_000}
        ],
    )
    assert contract.signing_rate == "1.0000"
    summary = contract_fx_summary(ap.session, contract.id, date(2026, 10, 31))
    assert summary.closing_rate == "1.0000"
    assert summary.unbilled_contract_value_eur_minor == 1_000_000
    assert summary.fx_movement_on_unbilled_exposure_since_signing_not_posted_minor == 0
    assert summary.unrealised_fx_on_debtor_minor == 0


def test_get_and_list(ap):
    contract = tw.register_contract(ap)
    assert get_contract(ap.session, contract.id).id == contract.id
    with pytest.raises(DocumentError) as raised:
        get_contract(ap.session, 9999)
    assert (raised.value.code, raised.value.http_status) == ("not_found", 404)
    rows, total = list_contracts(ap.session, [ap.mcuk])
    assert total == 1 and rows[0].contract.id == contract.id
    assert (rows[0].milestones_count, rows[0].milestones_linked_count) == (3, 0)
    assert list_contracts(ap.session, [ap.company_ids["MIEG"]]) == ([], 0)
    assert list_contracts(ap.session)[1] == 1


@pytest.mark.parametrize(
    ("number", "code"),
    [
        ("CT-UK-2026-07", "invalid_contract_number"),
        ("CT-XX-2026-007", "invalid_contract_number"),
        ("ct-uk-2026-007", "invalid_contract_number"),
        ("CT-UK-2026-0007", "invalid_contract_number"),
        ("CT-EU-2026-007", "contract_number_company_mismatch"),
        ("CT-ME-2026-007", "contract_number_company_mismatch"),
    ],
)
def test_the_number_must_match_the_format_and_the_company(ap, number, code):
    _refused(ap, code, contract_number=number)


def test_a_duplicate_number_is_refused(ap):
    tw.register_contract(ap)
    error = _refused(ap, "duplicate_contract_number")
    assert error.http_status == 409


def test_customer_and_project_must_belong_to_the_company(ap):
    mieg = ap.company_ids["MIEG"]
    foreign_customer = Customer(
        company_id=mieg,
        code="CUS-EU-TEST",
        name="Test customer EU",
        country_code="DE",
        currency_code="EUR",
        payment_terms_days=30,
    )
    foreign_project = Project(
        code="MIP",
        name="MIEG test project",
        company_id=mieg,
        location="Berlin",
        project_type="road",
    )
    ap.session.add_all([foreign_customer, foreign_project])
    ap.session.flush()
    _refused(ap, "unknown_customer", customer_id=foreign_customer.id)
    _refused(ap, "unknown_customer", customer_id=None)
    _refused(ap, "unknown_project", project_id=foreign_project.id)
    _refused(ap, "unknown_project", project_id=None)
    inactive = tw.ensure_noordzee(ap)
    inactive.is_active = False
    ap.session.flush()
    _refused(ap, "customer_inactive", customer_id=inactive.id)


def test_currency_must_be_active_and_value_positive(ap):
    _refused(ap, "unknown_currency", currency_code="ZZZ")
    ap.session.get(Currency, "AED").is_active = False
    ap.session.flush()
    _refused(ap, "unknown_currency", currency_code="AED")
    _refused(ap, "invalid_amount", contract_value_minor=0)
    _refused(ap, "invalid_amount", contract_value_minor=-5)
    _refused(ap, "invalid_amount", contract_value_minor=True)
    _refused(ap, "invalid_amount", contract_value_minor=1.5)


def test_the_signing_rate_must_exist_for_the_signed_date(ap):
    error = _refused(ap, "rate_not_found", signed_on="2026-10-02")
    assert error.extra["rate_date"] == "2026-10-02"
    _refused(ap, "invalid_date", signed_on="15/09/2026")
    _refused(ap, "invalid_date", signed_on=None)


def test_title_is_required(ap):
    _refused(ap, "invalid_text", title="   ")


def test_milestones_are_validated(ap):
    base = tw.contract_data(ap)["milestones"]
    _refused(ap, "milestones_required", milestones=[])
    _refused(ap, "milestones_required", milestones=None)
    _refused(ap, "invalid_milestone", milestones=["x"])
    dup = [dict(base[0]), {**base[1], "code": base[0]["code"]}, base[2]]
    _refused(ap, "milestone_code_duplicate", milestones=dup)
    wrong_share = [{**base[0], "share_percent": "41"}, *base[1:]]
    assert (
        _refused(ap, "milestone_shares_invalid", milestones=wrong_share).extra["total"] == "101.00"
    )
    wrong_amount = [{**base[0], "amount_minor": base[0]["amount_minor"] + 1}, *base[1:]]
    _refused(ap, "milestone_amounts_invalid", milestones=wrong_amount)
    for bad in ("abc", "40.123", "-5", "0", "100.01", True, 40.0):
        _refused(ap, "invalid_share", milestones=[{**base[0], "share_percent": bad}, *base[1:]])
    _refused(ap, "invalid_amount", milestones=[{**base[0], "amount_minor": 0}, *base[1:]])
    _refused(ap, "invalid_text", milestones=[{**base[0], "code": " "}, *base[1:]])


def test_shares_are_normalised_to_two_decimals(ap):
    base = tw.contract_data(ap)["milestones"]
    odd = [
        {**base[0], "share_percent": 40},
        {**base[1], "share_percent": "35.0"},
        {**base[2], "share_percent": "25"},
    ]
    contract = tw.register_contract(ap, milestones=odd)
    assert [m.share_percent for m in list_milestones(ap.session, contract.id)] == [
        "40.00",
        "35.00",
        "25.00",
    ]


def test_nothing_is_saved_when_a_milestone_fails(ap):
    base = tw.contract_data(ap)["milestones"]
    _refused(
        ap, "milestone_shares_invalid", milestones=[{**base[0], "share_percent": "41"}, *base[1:]]
    )
    assert list_contracts(ap.session)[1] == 0
    assert not ap.session.scalars(select(AuditLog).where(AuditLog.entity_type == "contract")).all()


# --- linking ------------------------------------------------------------------------------------


def _link(ap, contract, milestone, invoice):
    return link_milestone_invoice(ap.session, ap.u(HANNAH), contract.id, milestone.id, invoice.id)


def _refused_link(ap, code, contract, milestone, invoice, status=None):
    with pytest.raises(DocumentError) as raised:
        _link(ap, contract, milestone, invoice)
    assert raised.value.code == code, raised.value.message
    if status:
        assert raised.value.http_status == status
    return raised.value


def test_link_sets_who_when_and_audits(ap):
    contract, invoice, _, _ = tw.contract_world(ap, link=False, receive=False)
    first = list_milestones(ap.session, contract.id)[0]
    linked = _link(ap, contract, first, invoice)
    assert linked.customer_invoice_id == invoice.id
    assert linked.linked_by_user_id == ap.u(HANNAH) and linked.linked_at is not None
    audit = ap.session.scalars(
        select(AuditLog).where(AuditLog.action == "contract.milestone_linked")
    ).one()
    assert audit.entity_type == "contract" and audit.actor_user_id == ap.u(HANNAH)
    rows, _ = list_contracts(ap.session, [ap.mcuk])
    assert rows[0].milestones_linked_count == 1


def test_a_milestone_links_once_and_an_invoice_to_one_milestone(ap):
    contract, invoice, _, _ = tw.contract_world(ap, link=False, receive=False)
    first, second, _third = list_milestones(ap.session, contract.id)
    _link(ap, contract, first, invoice)
    _refused_link(ap, "milestone_already_linked", contract, first, invoice, 409)
    # the same invoice for another milestone: refused on the amount before the one-link rule, so
    # build a contract whose two milestones have the same amount
    twin = tw.register_contract(
        ap,
        contract_number="CT-UK-2026-009",
        contract_value_minor=first.amount_minor * 2,
        milestones=[
            {
                "code": "T1",
                "description": "T1",
                "share_percent": "50",
                "amount_minor": first.amount_minor,
            },
            {
                "code": "T2",
                "description": "T2",
                "share_percent": "50",
                "amount_minor": first.amount_minor,
            },
        ],
    )
    t1, t2 = list_milestones(ap.session, twin.id)
    _refused_link(ap, "invoice_already_linked", twin, t1, invoice, 409)
    assert t2.customer_invoice_id is None
    assert second.customer_invoice_id is None


def test_link_refusals(ap):
    contract, invoice, _, _ = tw.contract_world(ap, link=False, receive=False)
    first, second, _ = list_milestones(ap.session, contract.id)
    # amount: gross must equal the milestone's amount
    _refused_link(ap, "amount_mismatch", contract, second, invoice)
    # not approved
    draft = tw.customer_invoice(
        ap,
        customer_code=tw.spec()["inputs"]["customer"]["code"],
        amount_minor=first.amount_minor,
        on=INVOICE_DAY,
        approve=False,
    )
    _refused_link(ap, "invoice_not_approved", contract, first, draft)
    # other customer
    other = tw.customer_invoice(
        ap,
        customer_code="CUS-UK-TEST",
        amount_minor=first.amount_minor,
        on=INVOICE_DAY,
    )
    _refused_link(ap, "customer_mismatch", contract, first, other)
    # other currency: a GBP contract of the same customer, linked to the EUR invoice
    gbp_contract = tw.register_contract(
        ap,
        contract_number="CT-UK-2026-011",
        currency_code="GBP",
        signed_on=INVOICE_DAY.isoformat(),
        contract_value_minor=first.amount_minor,
        milestones=[
            {
                "code": "G",
                "description": "G",
                "share_percent": "100",
                "amount_minor": first.amount_minor,
            }
        ],
    )
    (gbp_milestone,) = list_milestones(ap.session, gbp_contract.id)
    _refused_link(ap, "currency_mismatch", gbp_contract, gbp_milestone, invoice)  # unknown ids
    with pytest.raises(DocumentError) as raised:
        link_milestone_invoice(ap.session, ap.u(HANNAH), contract.id, 9999, invoice.id)
    assert raised.value.http_status == 404
    with pytest.raises(DocumentError) as raised:
        link_milestone_invoice(ap.session, ap.u(HANNAH), contract.id, first.id, 9999)
    assert raised.value.code == "unknown_invoice"
    with pytest.raises(DocumentError) as raised:
        link_milestone_invoice(ap.session, ap.u(HANNAH), 9999, first.id, invoice.id)
    assert raised.value.http_status == 404
    assert first.customer_invoice_id is None


def test_a_milestone_of_another_contract_is_not_found(ap):
    contract, invoice, _, _ = tw.contract_world(ap, link=False, receive=False)
    other_contract = tw.register_contract(
        ap,
        contract_number="CT-UK-2026-010",
        milestones=[
            {"code": "Z", "description": "Z", "share_percent": "100", "amount_minor": 200000000}
        ],
    )
    (foreign_milestone,) = list_milestones(ap.session, other_contract.id)
    with pytest.raises(DocumentError) as raised:
        link_milestone_invoice(
            ap.session, ap.u(HANNAH), contract.id, foreign_milestone.id, invoice.id
        )
    assert raised.value.code == "not_found"


def test_an_invoice_of_another_company_is_refused(ap):
    from app.engines.ar import create_customer

    contract, _, _, _ = tw.contract_world(ap, link=False, receive=False)
    first = list_milestones(ap.session, contract.id)[0]
    mieg = ap.company_ids["MIEG"]
    ap.session.add(
        Project(
            code="MIP",
            name="MIEG test project",
            company_id=mieg,
            location="Berlin",
            project_type="road",
        )
    )
    ap.session.flush()
    customer = create_customer(
        ap.session,
        ap.u("emma.whitfield"),
        {
            "company_id": mieg,
            "code": "CUS-EU-TEST",
            "name": "Test customer EU",
            "country_code": "DE",
            "currency_code": "EUR",
            "payment_terms_days": 30,
        },
    )
    from app.engines.ar import (
        approve_customer_invoice,
        create_customer_invoice_draft,
        submit_customer_invoice,
    )

    foreign = create_customer_invoice_draft(
        ap.session,
        ap.u("emma.whitfield"),
        {
            "company_id": mieg,
            "customer_code": customer.code,
            "invoice_date": INVOICE_DAY,
            "project_code": "MIP",
            "description": "MIEG invoice",
            "lines": [
                {"description": "x", "project_code": "MIP", "amount_minor": first.amount_minor}
            ],
        },
    )
    submit_customer_invoice(ap.session, ap.u("emma.whitfield"), foreign.id)
    approve_customer_invoice(ap.session, ap.u("james.holloway"), foreign.id)
    _refused_link(ap, "unknown_invoice", contract, first, foreign)


def test_the_unknown_user_is_refused(ap):
    with pytest.raises(DocumentError) as raised:
        create_contract(ap.session, 99999, tw.contract_data(ap))
    assert raised.value.code == "unknown_user"
