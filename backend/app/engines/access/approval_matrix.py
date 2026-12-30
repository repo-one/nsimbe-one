"""The approval matrix (Day 9, plan D9; AC7).

A band says who may approve a document type, in one company, between two FUNCTIONAL amounts in
minor units (`approval_matrix`: inclusive at both ends, a NULL maximum is open-ended, bands of one
company and document type never overlap). The bands are synthetic demonstration values (seeded by
`app.demo_data.access_controls`); the matrix is read-only in the application.

`validate_approval(session, *, document_type, company_id, amount_minor, approver_user_id,
preparer_user_id) -> list[Reason]`

Inputs
    document_type     one of `access_controls.DOCUMENT_TYPES` (`manual_journal`, `ap_invoice`, ...).
    company_id        the company the document belongs to.
    amount_minor      the document's functional amount in minor units (never negative).
    approver_user_id  the user approving (or releasing / closing).
    preparer_user_id  who prepared the document, or None when the document has no preparer.

Output: the list of reasons the approval is refused, empty when it is allowed. In this order:
    `approval_matrix_missing`   no band covers the amount for this company and document type
                                (fail closed: nothing else is checked);
    `approval_limit_exceeded`   the approver holds none of the band's roles in this company, today.
                                A company-scoped role counts only in its own company; a group-scope
                                role (company NULL, only for roles that allow it) counts in every
                                company (the same rules as `app.permissions.access.load_access`);
    `segregation_of_duties`     the approver is the preparer.
Each reason carries a message and a `detail` dict (band minimum and maximum, required roles, the
roles the approver holds).

`require_approval(...)` takes the same inputs and raises `DocumentError` (HTTP 403) with the code
of the first reason, and every reason in `extra["reasons"]`. It reads only; call it before any
state change. Where an engine already refuses the preparer with its own 403
`segregation_of_duties`, that check runs first so its error is unchanged.
"""

import json
from dataclasses import dataclass, field

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.ledger.money import convert_half_up
from app.models import ApprovalMatrix, Role, UserRole
from app.permissions.access import effective_assignment, today, valid_on

MATRIX_MISSING = "approval_matrix_missing"
LIMIT_EXCEEDED = "approval_limit_exceeded"
SEGREGATION = "segregation_of_duties"


@dataclass(frozen=True)
class Reason:
    code: str
    message: str
    detail: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "detail": dict(self.detail)}


def find_band(
    session: Session, company_id: int, document_type: str, amount_minor: int
) -> ApprovalMatrix | None:
    """The band covering `amount_minor` (inclusive bounds), or None."""
    if isinstance(amount_minor, bool) or not isinstance(amount_minor, int):
        return None
    return session.scalars(
        select(ApprovalMatrix).where(
            ApprovalMatrix.company_id == company_id,
            ApprovalMatrix.document_type == document_type,
            ApprovalMatrix.min_amount_minor <= amount_minor,
            or_(
                ApprovalMatrix.max_amount_minor.is_(None),
                ApprovalMatrix.max_amount_minor >= amount_minor,
            ),
        )
    ).first()


def band_roles(band: ApprovalMatrix) -> list[str]:
    return list(json.loads(band.approver_roles))


def roles_held(session: Session, user_id: int, company_id: int) -> set[str]:
    """Role codes the user holds in the company today: company-scoped assignments for that
    company and effective group-scope assignments."""
    day = today()
    return set(
        session.scalars(
            select(Role.code)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(
                UserRole.user_id == user_id,
                or_(UserRole.company_id == company_id, UserRole.company_id.is_(None)),
                effective_assignment(),
                *valid_on(day),
            )
        )
    )


def _band_text(band: ApprovalMatrix) -> str:
    high = "no upper limit" if band.max_amount_minor is None else str(band.max_amount_minor)
    return f"{band.min_amount_minor} to {high} (functional minor units)"


def validate_approval(
    session: Session,
    *,
    document_type: str,
    company_id: int,
    amount_minor: int,
    approver_user_id: int,
    preparer_user_id: int | None,
) -> list[Reason]:
    """The reasons this approval is refused (see the module docstring); empty when allowed."""
    band = find_band(session, company_id, document_type, amount_minor)
    if band is None:
        return [
            Reason(
                MATRIX_MISSING,
                f"No approval band covers {amount_minor} (functional minor units) for "
                f"{document_type} in this company, so nobody may approve it.",
                {"document_type": document_type, "amount_minor": amount_minor},
            )
        ]
    required = band_roles(band)
    held = roles_held(session, approver_user_id, company_id)
    reasons: list[Reason] = []
    if not held.intersection(required):
        reasons.append(
            Reason(
                LIMIT_EXCEEDED,
                f"{document_type} of {amount_minor} falls in the band {_band_text(band)}, which "
                f"only {', '.join(required)} may approve in this company.",
                {
                    "document_type": document_type,
                    "amount_minor": amount_minor,
                    "band_min_minor": band.min_amount_minor,
                    "band_max_minor": band.max_amount_minor,
                    "required_roles": required,
                    "approver_roles": sorted(held),
                },
            )
        )
    if preparer_user_id is not None and approver_user_id == preparer_user_id:
        reasons.append(
            Reason(
                SEGREGATION,
                "The approver must be a different user from the preparer.",
                {"document_type": document_type},
            )
        )
    return reasons


def require_approval(
    session: Session,
    *,
    document_type: str,
    company_id: int,
    amount_minor: int,
    approver_user_id: int,
    preparer_user_id: int | None,
) -> None:
    """Raise `DocumentError` (403, the first reason's code) unless the approval is allowed."""
    reasons = validate_approval(
        session,
        document_type=document_type,
        company_id=company_id,
        amount_minor=amount_minor,
        approver_user_id=approver_user_id,
        preparer_user_id=preparer_user_id,
    )
    if reasons:
        first = reasons[0]
        extra = dict(first.detail)
        extra["reasons"] = [reason.as_dict() for reason in reasons]
        raise DocumentError(first.code, first.message, 403, extra)


def functional_debit_total(lines) -> int:
    """Functional total debit of sub-ledger lines not yet posted (`SubledgerLine`s): a line's own
    functional amount when it has one, else HALF_UP(transaction amount x rate)."""
    total = 0
    for line in lines:
        if line.side != "Dr":
            continue
        if line.functional_amount_minor is not None:
            total += line.functional_amount_minor
        else:
            total += convert_half_up(line.transaction_amount_minor, line.exchange_rate)
    return total
