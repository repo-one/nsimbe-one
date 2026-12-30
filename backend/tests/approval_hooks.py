"""Shared helpers for the hook tests (Day 9 P4 round 2; no tests in this module).

Each hooked approve function is run for real, on a document built through the engines, with the
approver given exactly one role. The document's natural functional amount `A` (an independent
figure the test computes, never read back from the hook) is made the company's band boundary:

- `at_threshold`: boundary = A, so the document sits exactly ON the top of the lower band; a
  lower-band-only role approves it;
- `above_refused`: boundary = A - 1, so the document is exactly ONE above the lower band; the same
  role is refused 403 `approval_limit_exceeded` (`approval_matrix_missing` where the type has no
  upper band) and nothing changes: the document status, the journal and ledger row counts;
- `upper_accepted`: boundary = A - 1; FD (and GROUP_FD, group scope) approve it where an upper
  band exists, and are refused where it does not.

A hook that read the wrong amount (for example the foreign-currency minor units instead of the
functional figure) lands on the wrong side of a boundary set from the independent figure and fails
one of the three.
"""

import json
from datetime import date

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.demo_data.access_controls import DOCUMENT_TYPES, lower_roles, upper_roles
from app.engines.access.approval_matrix import LIMIT_EXCEEDED, MATRIX_MISSING
from app.engines.errors import DocumentError
from app.engines.ledger.service import JournalError
from app.models import ApprovalMatrix, JournalHeader, LedgerEntry, Role, UserRole

SCENARIOS = ("at_threshold", "above_refused", "upper_accepted_fd", "upper_accepted_group_fd")
DOCS = {d.code: d for d in DOCUMENT_TYPES}


def set_boundary(session: Session, company_id: int, doc_code: str, boundary: int) -> None:
    """Re-cut the company's bands of the type: lower 0..boundary, upper boundary+1.. (roles as
    seeded)."""
    rows = session.scalars(
        select(ApprovalMatrix)
        .where(ApprovalMatrix.company_id == company_id, ApprovalMatrix.document_type == doc_code)
        .order_by(ApprovalMatrix.min_amount_minor)
    ).all()
    lower, *rest = rows
    roles = [json.loads(r.approver_roles) for r in rows]
    note = lower.note
    session.execute(
        delete(ApprovalMatrix).where(
            ApprovalMatrix.company_id == company_id, ApprovalMatrix.document_type == doc_code
        )
    )
    session.flush()
    session.add(
        ApprovalMatrix(
            company_id=company_id,
            document_type=doc_code,
            min_amount_minor=0,
            max_amount_minor=boundary,
            approver_roles=json.dumps(roles[0]),
            note=note,
        )
    )
    if rest:
        session.add(
            ApprovalMatrix(
                company_id=company_id,
                document_type=doc_code,
                min_amount_minor=boundary + 1,
                max_amount_minor=None,
                approver_roles=json.dumps(roles[1]),
                note=note,
            )
        )
    session.flush()


def act_as(session: Session, user_id: int, role_code: str, company_id: int) -> None:
    """Give the user exactly one role (GROUP_FD at group scope, any other in the company)."""
    session.execute(delete(UserRole).where(UserRole.user_id == user_id))
    role = session.scalars(select(Role).where(Role.code == role_code)).one()
    session.add(
        UserRole(
            user_id=user_id,
            role_id=role.id,
            company_id=None if role_code == "GROUP_FD" else company_id,
            valid_from=date(2025, 1, 1),
        )
    )
    session.flush()


def lower_only_role(doc_code: str) -> str:
    """A role in the lower band that is not in the upper band (the day-1-8 approver below FD)."""
    doc = DOCS[doc_code]
    upper = set(upper_roles(doc))
    return next(role for role in lower_roles(doc) if role not in upper)


def counts(session: Session) -> tuple[int, int]:
    return (
        session.scalar(select(func.count()).select_from(JournalHeader)),
        session.scalar(select(func.count()).select_from(LedgerEntry)),
    )


def refusal_of(call) -> DocumentError | JournalError:
    with pytest.raises((DocumentError, JournalError)) as raised:
        call()
    return raised.value


def exercise(
    scenario: str,
    *,
    session: Session,
    company_id: int,
    doc_code: str,
    amount: int,
    user_id: int,
    approve,
    status,
) -> None:
    """Run one scenario. `approve(user_id)` calls the real approve function; `status()` returns the
    document's status string."""
    has_upper = bool(upper_roles(DOCS[doc_code]))
    lower_only = lower_only_role(doc_code)
    assert amount > 1, "the document must have a functional amount above 1"
    before = (status(), *counts(session))

    if scenario == "at_threshold":
        set_boundary(session, company_id, doc_code, amount)
        act_as(session, user_id, lower_only, company_id)
        approve(user_id)
        assert status() != before[0], "the approval was accepted and the document moved on"
        return

    set_boundary(session, company_id, doc_code, amount - 1)
    if scenario == "above_refused":
        act_as(session, user_id, lower_only, company_id)
        error = refusal_of(lambda: approve(user_id))
        assert error.http_status == 403
        assert error.code == (LIMIT_EXCEEDED if has_upper else MATRIX_MISSING), error.message
        if has_upper:
            assert error.extra["required_roles"] == list(upper_roles(DOCS[doc_code]))
            assert error.extra["band_min_minor"] == amount
        assert error.extra["amount_minor"] == amount, "the hook measured the functional amount"
        session.expire_all()
        assert (status(), *counts(session)) == before, "nothing changed"
        return

    role = "FD" if scenario == "upper_accepted_fd" else "GROUP_FD"
    act_as(session, user_id, role, company_id)
    if role in upper_roles(DOCS[doc_code]):
        approve(user_id)
        assert status() != before[0]
    else:  # no upper band, or the role does not hold the permission (GROUP_FD on receipts)
        error = refusal_of(lambda: approve(user_id))
        assert error.http_status == 403
        assert error.code == (LIMIT_EXCEEDED if has_upper else MATRIX_MISSING)
        session.expire_all()
        assert (status(), *counts(session)) == before
