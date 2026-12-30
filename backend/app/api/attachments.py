"""Evidence files (Day 9, plan D11): JSON base64 upload, metadata and download."""

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import attachments as schemas
from app.services import attachments as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
DOWNLOAD_RESPONSE = {
    200: {
        "description": "The stored file, never rendered: `Content-Disposition: attachment` and "
        "`X-Content-Type-Options: nosniff`.",
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    }
}


@router.post(
    "/attachments",
    response_model=schemas.AttachmentView,
    status_code=201,
    tags=["evidence"],
    summary="Upload an evidence file (JSON, base64)",
    description="Needs a permission that attaches evidence in the company (`controls.test`, "
    "`findings.raise`, `findings.close`, `findings.respond` or `compliance.complete`). The file "
    "is `{filename, content_type, content_base64}`, 1 byte to 2 MB; PDF, PNG, JPEG, CSV or TXT, "
    "checked by declared type, extension and magic bytes (422 `attachment_rejected`). The name is "
    "reduced to a safe basename; the bytes are stored content-addressed by SHA-256, never "
    "executed. Audited.",
    responses=WRITE,
)
def upload(body: schemas.AttachmentUpload, db: Session = Db, access: AccessContext = Access):
    return service.upload(db, access, body)


@router.get(
    "/attachments/{attachment_id}",
    response_model=schemas.AttachmentView,
    tags=["evidence"],
    summary="Evidence file details (with its SHA-256)",
    description="Needs a read permission in the file's company (`controls.read`, "
    "`findings.read`, `compliance.read` or `audit.read`); a file of another company is 404.",
    responses=PROTECTED,
)
def get_attachment(attachment_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.get(db, access, attachment_id)


@router.get(
    "/attachments/{attachment_id}/download",
    response_class=Response,
    tags=["evidence"],
    summary="Download an evidence file",
    description="As the details route. The stored bytes are re-checked against the recorded "
    "SHA-256 (409 `attachment_integrity_failed` if they changed). Sent as an attachment with "
    "`X-Content-Type-Options: nosniff`.",
    responses={**PROTECTED, **DOWNLOAD_RESPONSE},
)
def download_attachment(attachment_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.download(db, access, attachment_id)
