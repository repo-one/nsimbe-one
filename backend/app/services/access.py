"""Access views (Day 9, AC7 and AC8): the role x permission matrix, effective access per user and
company, the segregation-of-duties conflict report and the approval matrix.

Everything is read live from the grants and assignments (nothing is stored) and is read-only:
there is no role editing and the approval matrix changes by migration or seed only. The matrix of
roles is the same for every company, so it needs `access.read` in any company the caller can
access; the other views are judged in the company asked for (`access.read` there).
"""

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo_data.access_controls import DOCUMENT_TYPES
from app.engines.access import matrix, sod
from app.engines.reporting.export import minor_text
from app.models import ApprovalMatrix, Company
from app.permissions import codes
from app.permissions.access import AccessContext
from app.services.documents import require_any
from app.services.errors import forbidden

LABEL = "Synthetic demonstration thresholds and delegations; changed by migration or seed only."
LABELS = {doc.code: doc.label for doc in DOCUMENT_TYPES}


def role_permissions(db: Session, access: AccessContext) -> dict:
    if codes.ACCESS_READ not in access.permissions:
        raise forbidden()
    grid = matrix.role_permission_matrix(db)
    return {
        "roles": [
            {"code": code, "name": name, "permissions": sorted(grid.grants[code])}
            for code, name in grid.roles
        ],
        "permissions": [
            {"code": code, "module": module, "roles": grid.roles_with(code)}
            for code, module in grid.permissions
        ],
        "allowed_actions": [],
    }


def users(db: Session, access: AccessContext, company_id: int) -> dict:
    require_any(access, company_id, codes.ACCESS_READ)
    rows = matrix.effective_access(db, company_id)
    items = [
        {
            "user_id": r.user_id,
            "username": r.username,
            "full_name": r.full_name,
            "company_id": r.company_id,
            "company_code": r.company_code,
            "roles": list(r.roles),
            "permissions": sorted(r.permissions),
        }
        for r in rows
    ]
    return {"items": items, "total": len(items)}


def sod_conflicts(db: Session, access: AccessContext, company_id: int) -> dict:
    require_any(access, company_id, codes.ACCESS_READ)
    found = sod.sod_conflicts(db, company_id)
    items = []
    for c in found:
        check = sod.DOCUMENT_CHECKS.get(c.mitigation) if c.mitigation else None
        if c.mitigated and check is not None:
            text = f"Mitigated by per-document SoD: {check.description}"
        else:
            text = "Unmitigated: no per-document check stands between the person and the risk."
        items.append(
            {
                "user_id": c.user_id,
                "username": c.username,
                "company_id": c.company_id,
                "company_code": c.company_code,
                "rule_code": c.rule_code,
                "rule_name": c.rule_name,
                "permission_a": c.permission_a,
                "permission_b": c.permission_b,
                "risk": c.risk,
                "roles_a": list(c.roles_a),
                "roles_b": list(c.roles_b),
                "mitigation": c.mitigation,
                "mitigated": c.mitigated,
                "mitigation_text": text,
                "status": "mitigated" if c.mitigated else "unmitigated",
            }
        )
    return {
        "items": items,
        "total": len(items),
        "unmitigated_count": sum(1 for item in items if not item["mitigated"]),
    }


def approval_matrix(db: Session, access: AccessContext, company_id: int) -> dict:
    require_any(access, company_id, codes.ACCESS_READ)
    currency = db.get(Company, company_id).functional_currency_code
    rows = db.scalars(
        select(ApprovalMatrix)
        .where(ApprovalMatrix.company_id == company_id)
        .order_by(ApprovalMatrix.document_type, ApprovalMatrix.min_amount_minor)
    ).all()
    order = {code: i for i, code in enumerate(LABELS)}
    rows = sorted(rows, key=lambda r: (order.get(r.document_type, 99), r.min_amount_minor))
    items = [
        {
            "id": r.id,
            "company_id": r.company_id,
            "document_type": r.document_type,
            "label": LABELS.get(r.document_type, r.document_type),
            "currency_code": currency,
            "min_amount_minor": r.min_amount_minor,
            "max_amount_minor": r.max_amount_minor,
            "min_amount": minor_text(r.min_amount_minor),
            "max_amount": None if r.max_amount_minor is None else minor_text(r.max_amount_minor),
            "approver_roles": list(json.loads(r.approver_roles)),
            "note": r.note,
        }
        for r in rows
    ]
    return {"items": items, "total": len(items), "labels": [LABEL]}
