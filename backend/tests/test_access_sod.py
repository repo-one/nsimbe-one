"""Day 9 P4: segregation of duties beyond the document (plan D10, AC8): the seeded rules, the live
conflict report (zero unmitigated conflicts in the seed; a constructed user holding a conflicting
pair is reported, per company), mitigation, and the idempotent rule seed."""

from datetime import timedelta

import access_world
import pytest
from sqlalchemy import select, update

from app.demo_data.access_controls import ADMIN_PERMISSION, SOD_RULES, seed_sod_rules
from app.engines.access.sod import (
    DOCUMENT_CHECKS,
    check_exists,
    sod_conflicts,
    unmitigated,
)
from app.models import Permission, Role, RolePermission, SodRule, User, UserRole
from app.permissions.access import today

seeded_template = access_world.seeded_template
seeded = access_world.seeded
seeded_readonly = access_world.seeded_readonly

DAY9_PERMISSIONS = {"periods.close", "periods.reopen", ADMIN_PERMISSION}


def add_role(s, username, role_code, company_code=None, valid_from=None, valid_to=None):
    role = s.session.scalars(select(Role).where(Role.code == role_code)).one()
    s.session.add(
        UserRole(
            user_id=s.uid(username),
            role_id=role.id,
            company_id=s.company_ids[company_code] if company_code else None,
            valid_from=valid_from or today() - timedelta(days=1),
            valid_to=valid_to,
        )
    )
    s.session.flush()


def grant(s, role_code, permission_code):
    """Make sure the permission exists and the role holds it (the Day 9 grants belong to the seed
    piece and may not be in the database yet)."""
    permission = s.session.scalars(
        select(Permission).where(Permission.code == permission_code)
    ).first()
    if permission is None:
        permission = Permission(code=permission_code, module="test", description=permission_code)
        s.session.add(permission)
        s.session.flush()
    role = s.session.scalars(select(Role).where(Role.code == role_code)).one()
    if s.session.get(RolePermission, (role.id, permission.id)) is None:
        s.session.add(RolePermission(role_id=role.id, permission_id=permission.id))
        s.session.flush()


# ---- the rules ---------------------------------------------------------------------------


def test_the_starter_rules_are_seeded(seeded_readonly):
    rules = {r.code: r for r in seeded_readonly.session.scalars(select(SodRule))}
    assert set(rules) == {spec.code for spec in SOD_RULES}
    pairs = {(r.permission_a, r.permission_b) for r in rules.values()}
    assert ("ap.suppliers.manage", "ap.payments.release") in pairs
    assert ("ap.payments.prepare", "ap.payments.release") in pairs
    assert ("ap.payments.approve", "ap.payments.release") in pairs
    assert ("workforce.employees.manage", "payroll.approve") in pairs
    assert ("bank.statements.import", "bank.reconciliations.approve") in pairs
    assert ("gl.journals.prepare", "periods.close") in pairs
    admin = [r for r in rules.values() if r.permission_a == ADMIN_PERMISSION]
    approvals = {r.permission_b for r in admin}
    assert {
        "gl.journals.approve",
        "ap.invoices.approve",
        "ap.payments.approve",
        "ap.payments.release",
        "ar.invoices.approve",
        "ar.receipts.approve",
        "bank.reconciliations.approve",
        "fx.revaluations.approve",
        "payroll.approve",
        "expenses.finance.approve",
        "periods.close",
    } == approvals


def test_every_rule_names_permissions_that_exist_or_are_day9(seeded_readonly):
    known = set(seeded_readonly.session.scalars(select(Permission.code)))
    for rule in seeded_readonly.session.scalars(select(SodRule)):
        for permission in (rule.permission_a, rule.permission_b):
            assert permission in known or permission in DAY9_PERMISSIONS, (rule.code, permission)


def test_every_named_mitigation_is_a_known_existing_document_check(seeded_readonly):
    keys = {
        r.mitigation_document_check
        for r in seeded_readonly.session.scalars(select(SodRule))
        if r.mitigation_document_check
    }
    assert keys
    assert keys <= set(DOCUMENT_CHECKS)
    assert all(check_exists(key) for key in DOCUMENT_CHECKS)


def test_check_exists_is_false_for_none_unknown_and_unimportable_checks(monkeypatch):
    assert check_exists(None) is False
    assert check_exists("") is False
    assert check_exists("no_such_check") is False
    broken = DOCUMENT_CHECKS["journal_approver_not_preparer"]
    monkeypatch.setitem(
        DOCUMENT_CHECKS,
        "broken",
        type(broken)("x", "app.engines.no_such_module:approve", None),
    )
    assert check_exists("broken") is False
    monkeypatch.setitem(
        DOCUMENT_CHECKS, "broken", type(broken)("x", "app.engines.ledger.service:nope", None)
    )
    assert check_exists("broken") is False


def test_the_rule_seed_is_idempotent_and_repairs(seeded):
    assert seed_sod_rules(seeded.session) == 0
    rule = seeded.session.scalars(select(SodRule)).first()
    rule.risk = "edited"
    seeded.session.flush()
    assert seed_sod_rules(seeded.session) == 1
    assert rule.risk != "edited"


# ---- the conflict report -----------------------------------------------------------------


def test_the_seed_has_no_unmitigated_conflicts(seeded_readonly):
    conflicts = sod_conflicts(seeded_readonly.session)
    assert unmitigated(conflicts) == []
    assert all(c.mitigated for c in conflicts)


def test_the_seed_conflicts_are_all_mitigated_and_are_the_two_known_pairs(seeded):
    """The Finance Director holds payment approval and release, and (once the Day 9 close grant
    exists, which the seed piece adds) the Financial Controller holds journal preparation and
    period close. Both are reported, and both are mitigated by a document-level check."""
    grant(seeded, "FC", "periods.close")
    conflicts = sod_conflicts(seeded.session)
    by_rule = {}
    for c in conflicts:
        by_rule.setdefault(c.rule_code, set()).add(c.username)
    assert set(by_rule) == {"SOD-JOURNAL-PREPARE-PERIOD-CLOSE", "SOD-PAYMENT-APPROVE-RELEASE"}
    assert by_rule["SOD-JOURNAL-PREPARE-PERIOD-CLOSE"] == {"richard.ashworth", "stefan.kruger"}
    assert by_rule["SOD-PAYMENT-APPROVE-RELEASE"] == {
        "alison.crowther",
        "matthias.richter",
        "omar.haddad",
    }
    mitigation = {c.rule_code: c.mitigation for c in conflicts}
    assert mitigation["SOD-JOURNAL-PREPARE-PERIOD-CLOSE"] == "journal_approver_not_preparer"
    assert mitigation["SOD-PAYMENT-APPROVE-RELEASE"] == "ap_payment_release_distinct_users"
    assert all(c.mitigated for c in conflicts)
    assert unmitigated(conflicts) == []


def test_one_user_cannot_approve_and_then_release_the_same_batch_the_mitigation_is_real():
    """The check the rule names exists in the engine: the releaser must differ from the creator
    and the approver (403 `segregation_of_duties`), and the table repeats it."""
    assert check_exists("ap_payment_release_distinct_users")
    assert "releaser_not_approver" in DOCUMENT_CHECKS["ap_payment_release_distinct_users"].database


def test_a_constructed_user_with_a_conflicting_pair_is_reported(seeded):
    # An AP officer (prepares payments, maintains suppliers) also becomes a Treasury Analyst (group
    # scope, releases payments).
    add_role(seeded, "sophie.hartley", "TREASURY_ANALYST")
    conflicts = sod_conflicts(seeded.session)
    found = {c.rule_code: c for c in conflicts if c.username == "sophie.hartley"}
    assert set(found) == {"SOD-PAYMENT-PREPARE-RELEASE", "SOD-SUPPLIER-PAYMENT-RELEASE"}
    prepare_release = found["SOD-PAYMENT-PREPARE-RELEASE"]
    assert prepare_release.company_code == "MCUK"
    assert prepare_release.roles_a == ("AP_OFFICER",)
    assert prepare_release.roles_b == ("TREASURY_ANALYST",)
    assert prepare_release.mitigated is True
    supplier_release = found["SOD-SUPPLIER-PAYMENT-RELEASE"]
    assert supplier_release.mitigated is False
    assert supplier_release.mitigation is None
    assert supplier_release.risk
    assert {c.rule_code for c in unmitigated(conflicts)} == {"SOD-SUPPLIER-PAYMENT-RELEASE"}
    # The group-scope role reaches every company, the AP assignment only MCUK.
    assert {c.company_code for c in conflicts if c.username == "sophie.hartley"} == {"MCUK"}


def test_roles_in_different_companies_do_not_combine(seeded):
    add_role(seeded, "anna.becker", "TREASURY_ANALYST", "MCUK")  # AP officer of MIEG
    conflicts = [c for c in sod_conflicts(seeded.session) if c.username == "anna.becker"]
    assert conflicts == []


def test_the_report_can_be_limited_to_one_company(seeded):
    add_role(seeded, "sophie.hartley", "TREASURY_ANALYST")
    add_role(seeded, "anna.becker", "TREASURY_ANALYST", "MIEG")
    mcuk = sod_conflicts(seeded.session, seeded.company_ids["MCUK"])
    mieg = sod_conflicts(seeded.session, seeded.company_ids["MIEG"])
    assert {c.company_code for c in mcuk} == {"MCUK"}
    assert {c.company_code for c in mieg} == {"MIEG"}
    assert "sophie.hartley" in {c.username for c in mcuk}
    assert "anna.becker" in {c.username for c in mieg}
    assert "sophie.hartley" not in {c.username for c in mieg}


def test_a_group_scope_conflict_is_reported_in_every_company(seeded):
    add_role(seeded, "harriet.lowe", "AP_OFFICER")  # group scope is refused: AP_OFFICER
    # AP_OFFICER does not allow group scope, so the assignment is not effective anywhere.
    assert [c for c in sod_conflicts(seeded.session) if c.username == "harriet.lowe"] == []
    # An FC (company-scoped) given the group-scope-capable Treasury role would be per company; use
    # a role that does allow group scope on both sides: GROUP_FD holds journals approve, and
    # SYS_ADMIN holds the administration permission.
    grant(seeded, "SYS_ADMIN", ADMIN_PERMISSION)
    add_role(seeded, "nicholas.ashdown", "SYS_ADMIN")  # GROUP_FD and SYS_ADMIN, both group scope
    conflicts = [c for c in sod_conflicts(seeded.session) if c.username == "nicholas.ashdown"]
    assert {c.company_code for c in conflicts} == {"MCUK", "MIEG", "MPME"}
    assert {c.rule_code for c in conflicts} >= {"SOD-ADMIN-GL-JOURNALS-APPROVE"}
    assert all(not c.mitigated for c in conflicts)


def test_the_administration_rules_are_unmitigated_and_say_why(seeded):
    rules = [r for r in seeded.session.scalars(select(SodRule)) if r.code.startswith("SOD-ADMIN")]
    assert rules
    assert all(r.mitigation_document_check is None for r in rules)
    assert all("not built" in r.risk for r in rules)


def test_an_expired_role_gives_no_conflict(seeded):
    add_role(
        seeded,
        "sophie.hartley",
        "TREASURY_ANALYST",
        valid_from=today() - timedelta(days=30),
        valid_to=today() - timedelta(days=1),
    )
    assert [c for c in sod_conflicts(seeded.session) if c.username == "sophie.hartley"] == []


def test_an_inactive_user_is_not_reported(seeded):
    add_role(seeded, "sophie.hartley", "TREASURY_ANALYST")
    seeded.session.execute(
        update(User).where(User.username == "sophie.hartley").values(is_active=False)
    )
    assert [c for c in sod_conflicts(seeded.session) if c.username == "sophie.hartley"] == []


def test_a_rule_naming_an_unknown_check_is_unmitigated(seeded):
    add_role(seeded, "sophie.hartley", "TREASURY_ANALYST")
    seeded.session.execute(
        update(SodRule)
        .where(SodRule.code == "SOD-PAYMENT-PREPARE-RELEASE")
        .values(mitigation_document_check="a_check_nobody_wrote")
    )
    conflicts = [c for c in sod_conflicts(seeded.session) if c.username == "sophie.hartley"]
    assert {c.rule_code for c in unmitigated(conflicts)} == {
        "SOD-PAYMENT-PREPARE-RELEASE",
        "SOD-SUPPLIER-PAYMENT-RELEASE",
    }


@pytest.mark.parametrize("rule", SOD_RULES, ids=lambda r: r.code)
def test_a_user_holding_both_permissions_of_each_rule_is_reported(seeded, rule):
    """Every seeded rule fires for a user who holds both of its permissions (the EMPLOYEE role is
    given them in this test database; callum.reid is an employee of MCUK), with the rule's
    mitigation flag."""
    for permission in (rule.permission_a, rule.permission_b):
        grant(seeded, "EMPLOYEE", permission)
    conflicts = [c for c in sod_conflicts(seeded.session) if c.username == "callum.reid"]
    hit = [c for c in conflicts if c.rule_code == rule.code]
    assert len(hit) == 1
    assert hit[0].mitigated is (rule.mitigation is not None)
    assert hit[0].company_code == "MCUK"
