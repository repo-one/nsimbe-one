"""Segregation of duties beyond the document (Day 9, plan D10; AC8): the live conflict report.

A rule (`sod_rules`) names two permissions that one person should not hold together. A conflict is
a user who, in one company, effectively holds both (roles in force today, group-scope roles
counting in every company; resolved by `engines.access.matrix`). Nothing is stored: the report is
computed from the live grants and assignments each time.

`mitigation_document_check` on a rule is the KEY of a document-level check in `DOCUMENT_CHECKS`
(for example approver differs from preparer). A conflict is `mitigated` only when that key is
known AND the engine function that enforces the check can be imported; a rule that names no check
(or one that does not exist) is reported `unmitigated`. A mitigation does not remove the
conflict from the report: it says what stands between the person and the harm.
"""

import importlib
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.access.matrix import UserCompanyAccess, effective_access
from app.models import SodRule


@dataclass(frozen=True)
class DocumentCheck:
    """A per-document segregation check: what it enforces and where."""

    description: str
    engine: str  # "package.module:function" that raises 403 `segregation_of_duties`
    database: str | None  # the table CHECK that repeats it, where one exists


DOCUMENT_CHECKS: dict[str, DocumentCheck] = {
    "ap_payment_release_distinct_users": DocumentCheck(
        "A payment batch is released by a user who is neither its creator nor its approver.",
        "app.engines.ap.payments:release_payment_batch",
        "payment_batches CHECK releaser_not_creator, releaser_not_approver",
    ),
    "ap_payment_approver_not_creator": DocumentCheck(
        "A payment batch is approved by a user other than its creator.",
        "app.engines.ap.payments:approve_payment_batch",
        "payment_batches CHECK approver_not_creator",
    ),
    "journal_approver_not_preparer": DocumentCheck(
        "A manual journal is approved and posted only with a second user on record: the approver "
        "differs from the preparer.",
        "app.engines.ledger.service:approve",
        "journal_headers CHECK approver_not_preparer, approved_has_distinct_approver",
    ),
}


def check_exists(key: str | None) -> bool:
    """True when `key` names a known document check whose engine function can be imported."""
    check = DOCUMENT_CHECKS.get(key) if key else None
    if check is None:
        return False
    module_name, _, function_name = check.engine.partition(":")
    try:
        return callable(getattr(importlib.import_module(module_name), function_name, None))
    except ImportError:
        return False


@dataclass(frozen=True)
class SodConflict:
    user_id: int
    username: str
    company_id: int
    company_code: str
    rule_code: str
    rule_name: str
    permission_a: str
    permission_b: str
    risk: str
    roles_a: tuple[str, ...]  # the user's roles giving permission_a in this company
    roles_b: tuple[str, ...]
    mitigation: str | None  # the rule's document-check key, as stored
    mitigated: bool


def conflicts_for(rules: list[SodRule], accesses: list[UserCompanyAccess]) -> list[SodConflict]:
    found = []
    for access in accesses:
        held = access.permission_roles
        for rule in rules:
            if rule.permission_a in held and rule.permission_b in held:
                found.append(
                    SodConflict(
                        user_id=access.user_id,
                        username=access.username,
                        company_id=access.company_id,
                        company_code=access.company_code,
                        rule_code=rule.code,
                        rule_name=rule.name,
                        permission_a=rule.permission_a,
                        permission_b=rule.permission_b,
                        risk=rule.risk,
                        roles_a=held[rule.permission_a],
                        roles_b=held[rule.permission_b],
                        mitigation=rule.mitigation_document_check,
                        mitigated=check_exists(rule.mitigation_document_check),
                    )
                )
    return found


def sod_conflicts(session: Session, company_id: int | None = None) -> list[SodConflict]:
    """Every (user, company, rule) where the user effectively holds both permissions, ordered by
    username, company code and rule code. `company_id` limits the report to one company."""
    rules = list(session.scalars(select(SodRule).order_by(SodRule.code)))
    accesses = effective_access(session, company_id)
    return conflicts_for(rules, accesses)


def unmitigated(conflicts: list[SodConflict]) -> list[SodConflict]:
    return [c for c in conflicts if not c.mitigated]
