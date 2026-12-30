"""Evidence files (Day 9, plan D11): upload, metadata and download.

A file belongs to one company. Every read first checks the caller's access to that company (404
for an inaccessible one, indistinguishable from a missing file) and a read permission there, then
`require_attachment` confirms the row's company before `open_attachment` re-checks the stored
bytes against the sha256. Uploading needs a permission that attaches evidence (a control test, a
finding or action, a compliance item) in the company. A download is always an attachment with
`X-Content-Type-Options: nosniff`; the file is never executed or rendered by the server.
"""

from fastapi import Response
from sqlalchemy.orm import Session

from app.engines.controls import evidence as engine
from app.models import Attachment
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas.attachments import AttachmentUpload
from app.services.assurance_common import held
from app.services.documents import Users, require_any, run
from app.services.errors import not_found

UPLOAD_PERMISSIONS = (
    codes.CONTROLS_TEST,
    codes.FINDINGS_RAISE,
    codes.FINDINGS_CLOSE,
    codes.FINDINGS_RESPOND,
    codes.COMPLIANCE_COMPLETE,
)
READ_PERMISSIONS = (
    codes.CONTROLS_READ,
    codes.FINDINGS_READ,
    codes.COMPLIANCE_READ,
    codes.AUDIT_READ,
)


def view(db: Session, access: AccessContext, attachment: Attachment) -> dict:
    return {
        "id": attachment.id,
        "company_id": attachment.company_id,
        "filename": attachment.filename,
        "content_type": attachment.content_type,
        "size_bytes": attachment.size_bytes,
        "sha256": attachment.sha256,
        "uploaded_by": Users(db).need(attachment.uploaded_by),
        "uploaded_at": attachment.uploaded_at,
        "download_url": f"/api/v1/attachments/{attachment.id}/download",
        "allowed_actions": ["download"]
        if any(code in held(access, attachment.company_id) for code in READ_PERMISSIONS)
        else [],
    }


def upload(db: Session, access: AccessContext, body: AttachmentUpload) -> dict:
    require_any(access, body.company_id, *UPLOAD_PERMISSIONS)
    attachment = run(
        db,
        lambda: engine.store_attachment(
            db,
            access.user.id,
            body.company_id,
            filename=body.filename,
            content_type=body.content_type,
            content_base64=body.content_base64,
        ),
    )
    return view(db, access, attachment)


def _readable(db: Session, access: AccessContext, attachment_id: int) -> Attachment:
    attachment = db.get(Attachment, attachment_id)
    if attachment is None:
        raise not_found()
    require_any(access, attachment.company_id, *READ_PERMISSIONS)
    # the row must belong to the company the caller was just judged in (404 across companies)
    return run(db, lambda: engine.require_attachment(db, attachment_id, attachment.company_id))


def get(db: Session, access: AccessContext, attachment_id: int) -> dict:
    return view(db, access, _readable(db, access, attachment_id))


def download(db: Session, access: AccessContext, attachment_id: int) -> Response:
    _readable(db, access, attachment_id)
    attachment, content = run(db, lambda: engine.open_attachment(db, attachment_id))
    return Response(
        content=content,
        media_type=attachment.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{attachment.filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "X-Attachment-Sha256": attachment.sha256,
        },
    )
