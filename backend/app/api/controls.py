"""Control register, live status and manual control tests (Day 9)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, OptionalId, RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import controls as schemas
from app.services import controls as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
CategoryParam = Annotated[schemas.Category | None, Query(description="`close` or `key`.")]
StatusParam = Annotated[schemas.TestStatus | None, Query()]


@router.get(
    "/controls",
    response_model=schemas.ControlPage,
    tags=["controls"],
    summary="The control register of a company",
    description="Needs `controls.read` in the company. Close controls (`category=close`, "
    "automated, they gate the period close) and manual key controls (`category=key`, tested and "
    "signed off by people, they never gate a close). `allowed_actions`: `test` when the caller may "
    "record a test of that control (the user access review is the auditor's, the other key "
    "controls are FC / FM).",
    responses=PROTECTED,
)
def list_controls(
    company_id: CompanyId,
    category: CategoryParam = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_controls(db, access, company_id, category)


@router.get(
    "/controls/{control_id}",
    response_model=schemas.ControlDetail,
    tags=["controls"],
    summary="One control: live status for a period and its stored history",
    description="Needs `controls.read` in the control's company. With `period_id`, an automated "
    "control is evaluated against the live ledger now (`live`; nothing is stored) and the history "
    "is limited to that period. `history` lists the stored results (automated: the measured "
    "values of each close attempt; manual: each test), newest first, at most 200.",
    responses=PROTECTED,
)
def get_control(
    control_id: RowId,
    period_id: OptionalId = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.control_detail(db, access, control_id, period_id)


@router.get(
    "/control-tests",
    response_model=schemas.ControlTestPage,
    tags=["controls"],
    summary="Manual control tests of a company",
    description="Needs `controls.read` in the company. Newest first; filter by control, period "
    "and status. Automated close results are not tests: read them from the close attempts.",
    responses=PROTECTED,
)
def list_tests(
    company_id: CompanyId,
    control_id: OptionalId = None,
    period_id: OptionalId = None,
    status: StatusParam = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.list_tests(db, access, company_id, control_id, period_id, status)


@router.post(
    "/control-tests",
    response_model=schemas.ControlTestDetail,
    status_code=201,
    tags=["controls"],
    summary="Record a manual control test (draft)",
    description="Needs `controls.test` in the control's company. The tester records the sample, "
    "steps and result (`effective` / `deficient`) as a draft. A test of the user access review is "
    "recorded by the AUDITOR only; the auditor records no other test (403 `forbidden`); the other "
    "manual key controls are FC / FM. 409 `control_not_manual` for a close control, "
    "`period_not_testable` for a future period. Audited.",
    responses=WRITE,
)
def create_test(body: schemas.ControlTestCreate, db: Session = Db, access: AccessContext = Access):
    return service.create_test(db, access, body)


@router.get(
    "/control-tests/{test_id}",
    response_model=schemas.ControlTestDetail,
    tags=["controls"],
    summary="One manual control test with its evidence and sign-offs",
    description="Needs `controls.read` in the test's company. Evidence attachments carry their "
    "sha256. `allowed_actions`: `edit`, `add_evidence`, `submit` (the tester, draft or returned), "
    "`sign_off`, `return` (a `controls.signoff` holder who is not the tester, submitted), "
    "`raise_finding` (a signed-off deficient test, for a `findings.raise` holder).",
    responses=PROTECTED,
)
def get_test(test_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get_test(db, access, test_id)


@router.put(
    "/control-tests/{test_id}",
    response_model=schemas.ControlTestDetail,
    tags=["controls"],
    summary="Change the sample, steps or result of your draft or returned test",
    description="Needs `controls.test`. Only the tester, only while the test is a draft or "
    "returned (409 `invalid_status` afterwards). A field left out is unchanged. Audited.",
    responses=WRITE,
)
def update_test(
    test_id: RowId,
    body: schemas.ControlTestUpdate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.update_test(db, access, test_id, body)


@router.post(
    "/control-tests/{test_id}/evidence",
    response_model=schemas.ControlTestDetail,
    status_code=201,
    tags=["controls"],
    summary="Add evidence to your draft or returned test",
    description="Needs `controls.test`. A note, optionally with an uploaded attachment of the "
    "same company (`POST /attachments`; 404 across companies), or - for the user access review "
    "only - `system_snapshot=true`: the live segregation-of-duties and access report of the "
    "company taken now, stored as a TXT attachment with its sha256. Audited.",
    responses=WRITE,
)
def add_evidence(
    test_id: RowId,
    body: schemas.EvidenceCreate,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.add_evidence(db, access, test_id, body)


@router.post(
    "/control-tests/{test_id}/submit",
    response_model=schemas.ControlTestDetail,
    tags=["controls"],
    summary="Submit your test for sign-off",
    description="Needs `controls.test`; the tester only. Needs the sample, the steps and at "
    "least one piece of evidence (422). Draft or returned to submitted. Audited.",
    responses=WRITE,
)
def submit_test(test_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.submit_test(db, access, test_id)


@router.post(
    "/control-tests/{test_id}/signoff",
    response_model=schemas.ControlTestDetail,
    tags=["controls"],
    summary="Sign off (accept) a submitted test",
    description="Needs `controls.signoff` in the test's company, and the signer is not the tester "
    "(403 `segregation_of_duties`; the database refuses it too). Submitted to signed off; the "
    "test is then frozen. Audited.",
    responses=WRITE,
)
def sign_off(
    test_id: RowId,
    body: schemas.SignoffBody,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.sign_off(db, access, test_id, body.comment)


@router.post(
    "/control-tests/{test_id}/return",
    response_model=schemas.ControlTestDetail,
    tags=["controls"],
    summary="Return a submitted test to the tester with a reason",
    description="Needs `controls.signoff`; not the tester. `reason` (3-500 characters). Submitted "
    "to returned; the tester may change it and submit again. Audited.",
    responses=WRITE,
)
def return_test(
    test_id: RowId,
    body: schemas.ReturnBody,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.return_test(db, access, test_id, body.reason)
