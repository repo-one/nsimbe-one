"""Contractor and assignment master data. Contractor codes are `CON-{CC}-{X}` and never change."""

from collections.abc import Mapping

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.ar.common import (
    as_date,
    as_int,
    as_text,
    audit,
    err,
    get_company,
    require_currency,
    require_user,
)
from app.engines.numbering import next_number, validate_number, validate_party_code
from app.models import (
    Contractor,
    ContractorAssignment,
    Permission,
    Project,
    Role,
    RolePermission,
    Timesheet,
    User,
    UserRole,
)
from app.models.contractors import ENGAGEMENT_TYPES
from app.permissions.access import effective_assignment, today, valid_on

MAX_RATE_MINOR = 10**9
APPROVE_PERMISSION = "timesheets.approve"


def user_holds_permission(session: Session, user_id: int, code: str, company_id: int) -> bool:
    """True if the user holds `code` in the company (company role, or group-scope role)."""
    rows = session.execute(
        select(UserRole.company_id)
        .join(Role, Role.id == UserRole.role_id)
        .join(RolePermission, RolePermission.role_id == Role.id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(
            UserRole.user_id == user_id,
            Permission.code == code,
            effective_assignment(),
            *valid_on(today()),
        )
    ).all()
    return any(row[0] is None or row[0] == company_id for row in rows)


def _engagement(value: object) -> str:
    if value not in ENGAGEMENT_TYPES:
        raise err("invalid_engagement_type", f"engagement_type must be one of {ENGAGEMENT_TYPES}.")
    return value


def create_contractor(session: Session, user_id: int, data: Mapping) -> Contractor:
    """Create a contractor (code, name, engagement type, active currency, payment terms)."""
    require_user(session, user_id)
    company = get_company(session, data)
    code = validate_party_code(data.get("code"), "contractor")
    name = as_text(data.get("name"), "name", maximum=200)
    if session.scalars(select(Contractor.id).where(Contractor.code == code)).first():
        raise err("code_in_use", f"Contractor code {code} is already in use.", 409)
    contractor = Contractor(
        company_id=company.id,
        code=code,
        name=name,
        contact_name=as_text(data.get("contact_name"), "contact_name", maximum=100, required=False),
        engagement_type=_engagement(data.get("engagement_type")),
        currency_code=require_currency(session, data.get("currency_code")),
        payment_terms_days=as_int(data.get("payment_terms_days"), "payment_terms_days", 0, 180),
        is_active=bool(data.get("is_active", True)),
    )
    session.add(contractor)
    session.flush()
    audit(session, user_id, company.id, "contractor", contractor.id, "created", code=code)
    return contractor


def update_contractor(
    session: Session, user_id: int, contractor_id: int, data: Mapping
) -> Contractor:
    require_user(session, user_id)
    contractor = session.get(Contractor, contractor_id)
    if contractor is None:
        raise err("not_found", "Contractor not found.", 404)
    if "code" in data and data["code"] != contractor.code:
        raise err("code_immutable", "A contractor code cannot be changed.", 409)
    changes: dict[str, object] = {}
    if "name" in data:
        changes["name"] = as_text(data["name"], "name", maximum=200)
    if "contact_name" in data:
        changes["contact_name"] = as_text(
            data["contact_name"], "contact_name", maximum=100, required=False
        )
    if "engagement_type" in data:
        changes["engagement_type"] = _engagement(data["engagement_type"])
    if "currency_code" in data:
        currency = require_currency(session, data["currency_code"])
        if (
            currency != contractor.currency_code
            and session.scalars(
                select(ContractorAssignment.id).where(
                    ContractorAssignment.contractor_id == contractor.id
                )
            ).first()
        ):
            raise err("currency_locked", "The currency cannot change once assignments exist.", 409)
        changes["currency_code"] = currency
    if "payment_terms_days" in data:
        changes["payment_terms_days"] = as_int(
            data["payment_terms_days"], "payment_terms_days", 0, 180
        )
    if "is_active" in data:
        changes["is_active"] = bool(data["is_active"])
    for field, value in changes.items():
        setattr(contractor, field, value)
    session.flush()
    audit(
        session, user_id, contractor.company_id, "contractor", contractor.id, "updated", **changes
    )
    return contractor


def _approver(session: Session, company_id: int, value: object) -> int:
    user = (
        session.get(User, value) if isinstance(value, int) and not isinstance(value, bool) else None
    )
    if user is None or not user.is_active:
        raise err("unknown_approver", f"Approver user {value!r} does not exist or is inactive.")
    if not user_holds_permission(session, user.id, APPROVE_PERMISSION, company_id):
        raise err(
            "approver_lacks_permission",
            f"User {user.username} does not hold {APPROVE_PERMISSION} in this company.",
        )
    return user.id


def _project(session: Session, company_id: int, code: object) -> Project:
    project = (
        session.scalars(select(Project).where(Project.code == code)).first()
        if isinstance(code, str)
        else None
    )
    if project is None or project.company_id != company_id:
        raise err("unknown_project", f"Project {code!r} does not exist in this company.")
    return project


def create_assignment(session: Session, user_id: int, data: Mapping) -> ContractorAssignment:
    """Create an assignment: contractor, project of the same company, rate > 0, dates, approver.

    `assignment_number` (ASG-UK-YYYY-NNN, year of the start date) is optional.
    """
    require_user(session, user_id)
    company = get_company(session, data)
    code = data.get("contractor_code")
    contractor = (
        session.scalars(
            select(Contractor).where(Contractor.code == code, Contractor.company_id == company.id)
        ).first()
        if isinstance(code, str)
        else None
    )
    if contractor is None:
        raise err("unknown_contractor", f"Contractor {code!r} does not exist in this company.")
    if not contractor.is_active:
        raise err("contractor_inactive", f"Contractor {contractor.code} is not active.")
    project = _project(session, company.id, data.get("project_code"))
    start = as_date(data.get("start_date"), "start_date")
    end = as_date(data.get("end_date"), "end_date")
    if end < start:
        raise err("invalid_dates", "The end date cannot be before the start date.")
    currency = require_currency(session, data.get("currency_code", contractor.currency_code))
    if currency != contractor.currency_code:
        raise err(
            "currency_mismatch", "The assignment currency must match the contractor currency."
        )
    number = data.get("assignment_number")
    if number:
        number = validate_number(session, company, "contractor_assignment", number, start)
    else:
        number = next_number(session, company, "contractor_assignment", start)
    assignment = ContractorAssignment(
        company_id=company.id,
        assignment_number=number,
        contractor_id=contractor.id,
        project_id=project.id,
        description=as_text(data.get("description"), "description", maximum=200),
        start_date=start,
        end_date=end,
        hourly_rate_minor=as_int(
            data.get("hourly_rate_minor"), "hourly_rate_minor", 1, MAX_RATE_MINOR
        ),
        currency_code=currency,
        approver_user_id=_approver(session, company.id, data.get("approver_user_id")),
        status="active",
    )
    session.add(assignment)
    session.flush()
    audit(
        session,
        user_id,
        company.id,
        "contractor_assignment",
        assignment.id,
        "created",
        number=number,
        contractor=contractor.code,
    )
    return assignment


def update_assignment(
    session: Session, user_id: int, assignment_id: int, data: Mapping
) -> ContractorAssignment:
    """Change description, approver, status; dates and rate only while no timesheet exists."""
    require_user(session, user_id)
    assignment = session.get(ContractorAssignment, assignment_id)
    if assignment is None:
        raise err("not_found", "Assignment not found.", 404)
    changes: dict[str, object] = {}
    if "description" in data:
        changes["description"] = as_text(data["description"], "description", maximum=200)
    if "approver_user_id" in data:
        changes["approver_user_id"] = _approver(
            session, assignment.company_id, data["approver_user_id"]
        )
    if "status" in data:
        if data["status"] not in ("active", "ended"):
            raise err("invalid_status_value", "status must be active or ended.")
        changes["status"] = data["status"]
    if {"start_date", "end_date", "hourly_rate_minor"} & set(data):
        if session.scalars(
            select(Timesheet.id).where(Timesheet.assignment_id == assignment.id)
        ).first():
            raise err(
                "assignment_in_use",
                "Dates and rate cannot change once timesheets exist for the assignment.",
                409,
            )
        start = as_date(data.get("start_date", assignment.start_date), "start_date")
        end = as_date(data.get("end_date", assignment.end_date), "end_date")
        if end < start:
            raise err("invalid_dates", "The end date cannot be before the start date.")
        changes["start_date"], changes["end_date"] = start, end
        if "hourly_rate_minor" in data:
            changes["hourly_rate_minor"] = as_int(
                data["hourly_rate_minor"], "hourly_rate_minor", 1, MAX_RATE_MINOR
            )
    for field, value in changes.items():
        setattr(assignment, field, value)
    session.flush()
    audit(
        session,
        user_id,
        assignment.company_id,
        "contractor_assignment",
        assignment.id,
        "updated",
        **changes,
    )
    return assignment
