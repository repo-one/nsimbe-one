"""Evidence file schemas (Day 9, plan D11): JSON base64 uploads, no multipart."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.assurance_common import ID, T100, Body, UserRef

# The engine accepts at most 2 MB of file (about 2.8 million base64 characters) and answers
# 422 `attachment_rejected`; this bound only stops a far larger request body early.
MAX_BASE64_CHARS = 3_000_000


class AttachmentUpload(Body):
    company_id: ID
    filename: T100 = Field(min_length=1, description="Basename only; unsafe characters become _.")
    content_type: T100 = Field(
        min_length=1, description="application/pdf, image/png, image/jpeg, text/csv, text/plain."
    )
    content_base64: str = Field(min_length=1, max_length=MAX_BASE64_CHARS)


class AttachmentView(BaseModel):
    id: int
    company_id: int
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    uploaded_by: UserRef
    uploaded_at: datetime
    download_url: str
    allowed_actions: list[str]
