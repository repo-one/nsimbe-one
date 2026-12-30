"""Evidence files (Day 9, plan D11): attachments without a new dependency.

A file arrives as JSON `{filename, content_type, content_base64}`. It is stored only when:

- the base64 is valid (strict alphabet, no data-URI prefix) and the decoded size is 1 byte to
  2 MB;
- the declared content type is one of PDF, PNG, JPEG, CSV or plain text, the extension of the
  (sanitised) filename matches that type, and the bytes start with that type's magic bytes (text
  types: valid UTF-8 with no NUL byte).

The filename is reduced to a basename of safe characters (no path, no traversal). The bytes are
stored content-addressed at `<evidence_dir>/<sha256[:2]>/<sha256>` (written once, atomically;
identical content reuses the file), never executed, and the sha256 is re-checked on every open.
The directory is read from the environment variable `NSIMBE_EVIDENCE_DIR` when it is needed
(default `<repo>/data/evidence`).

Callers own the transaction; every store writes an `attachment.uploaded` audit event.
"""

import base64
import binascii
import hashlib
import os
import re
import tempfile
from pathlib import Path

from sqlalchemy.orm import Session

from app.engines.audit.log import record_audit_event
from app.engines.errors import DocumentError
from app.models import Attachment
from app.models.controls import MAX_ATTACHMENT_BYTES

EVIDENCE_DIR_ENV = "NSIMBE_EVIDENCE_DIR"
MAX_FILENAME_LENGTH = 100
_SAFE_CHARACTERS = re.compile(r"[^A-Za-z0-9._ -]")
_STORAGE_KEY = re.compile(r"^[0-9a-f]{2}/[0-9a-f]{64}\Z")
# The longest base64 text a 2 MB file can have (4 characters per 3 bytes, plus padding).
_MAX_ENCODED_LENGTH = (MAX_ATTACHMENT_BYTES + 2) // 3 * 4

# declared content type -> (allowed extensions, magic prefix or None for text types)
ALLOWED_TYPES: dict[str, tuple[tuple[str, ...], bytes | None]] = {
    "application/pdf": ((".pdf",), b"%PDF-"),
    "image/png": ((".png",), b"\x89PNG\r\n\x1a\n"),
    "image/jpeg": ((".jpg", ".jpeg"), b"\xff\xd8\xff"),
    "text/csv": ((".csv",), None),
    "text/plain": ((".txt",), None),
}


def _reject(message: str) -> DocumentError:
    return DocumentError("attachment_rejected", message, 422)


def evidence_dir() -> Path:
    """The evidence directory: `NSIMBE_EVIDENCE_DIR`, else `<repo>/data/evidence`."""
    configured = os.environ.get(EVIDENCE_DIR_ENV)
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[4] / "data" / "evidence"


def sanitise_filename(filename: object) -> str:
    """Basename only, safe characters only, at most 100 characters (extension kept)."""
    if not isinstance(filename, str):
        raise _reject("The file name is required.")
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    name = _SAFE_CHARACTERS.sub("_", name).strip(" .")
    if not name or set(name) <= {"_", " ", "-", "."}:
        raise _reject("The file name has no usable characters.")
    if len(name) > MAX_FILENAME_LENGTH:
        stem, dot, extension = name.rpartition(".")
        if dot and 0 < len(extension) <= 10:
            name = stem[: MAX_FILENAME_LENGTH - len(extension) - 1] + "." + extension
        else:
            name = name[:MAX_FILENAME_LENGTH]
    return name


def _decode(content_base64: object) -> bytes:
    if not isinstance(content_base64, str) or not content_base64.strip():
        raise _reject("The file content is required (base64).")
    text = content_base64.strip()
    if len(text) > _MAX_ENCODED_LENGTH:
        raise _reject(f"The file is larger than {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB.")
    try:
        content = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise _reject("The file content is not valid base64.") from None
    if not content:
        raise _reject("The file is empty.")
    if len(content) > MAX_ATTACHMENT_BYTES:
        raise _reject(f"The file is larger than {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB.")
    return content


def _check_type(filename: str, content_type: object, content: bytes) -> str:
    declared = str(content_type or "").split(";", 1)[0].strip().lower()
    rule = ALLOWED_TYPES.get(declared)
    if rule is None:
        raise _reject("Only PDF, PNG, JPEG, CSV and TXT files are accepted.")
    extensions, magic = rule
    if not filename.lower().endswith(extensions):
        raise _reject(f"The file extension does not match its type ({declared}).")
    if magic is not None:
        if not content.startswith(magic):
            raise _reject(f"The file content is not a {declared} file.")
    else:
        if b"\x00" in content:
            raise _reject("A text file cannot contain NUL bytes.")
        try:
            content.decode("utf-8")
        except UnicodeDecodeError:
            raise _reject("A text file must be valid UTF-8.") from None
    return declared


def _write_once(path: Path, content: bytes) -> None:
    """Write `content` at `path` unless an identical file is already there (atomic replace)."""
    if path.is_file() and path.stat().st_size == len(content):
        if hashlib.sha256(path.read_bytes()).digest() == hashlib.sha256(content).digest():
            return
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".part-")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(content)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def store_attachment(
    session: Session,
    user_id: int,
    company_id: int,
    *,
    filename: str,
    content_type: str,
    content_base64: str,
) -> Attachment:
    """Validate and store one file and add its `attachments` row (flushed, not committed)."""
    content = _decode(content_base64)
    safe_name = sanitise_filename(filename)
    declared = _check_type(safe_name, content_type, content)
    digest = hashlib.sha256(content).hexdigest()
    storage_key = f"{digest[:2]}/{digest}"
    _write_once(evidence_dir() / digest[:2] / digest, content)
    attachment = Attachment(
        company_id=company_id,
        filename=safe_name,
        content_type=declared,
        size_bytes=len(content),
        sha256=digest,
        storage_key=storage_key,
        uploaded_by=user_id,
    )
    session.add(attachment)
    session.flush()
    record_audit_event(
        session,
        actor_user_id=user_id,
        company_id=company_id,
        action="attachment.uploaded",
        entity_type="attachment",
        entity_id=attachment.id,
        detail={
            "filename": safe_name,
            "content_type": declared,
            "size_bytes": len(content),
            "sha256": digest,
        },
    )
    return attachment


def get_attachment(session: Session, attachment_id: int) -> Attachment:
    attachment = session.get(Attachment, attachment_id)
    if attachment is None:
        raise DocumentError("not_found", "Attachment not found.", 404)
    return attachment


def require_attachment(session: Session, attachment_id: int, company_id: int) -> Attachment:
    """The attachment, which must belong to `company_id` (else 404, as if it did not exist)."""
    attachment = session.get(Attachment, attachment_id)
    if attachment is None or attachment.company_id != company_id:
        raise DocumentError("not_found", "Attachment not found.", 404)
    return attachment


def open_attachment(session: Session, attachment_id: int) -> tuple[Attachment, bytes]:
    """The attachment row and its bytes, after re-checking the file against the stored sha256."""
    attachment = get_attachment(session, attachment_id)
    if not _STORAGE_KEY.match(attachment.storage_key) or not attachment.storage_key.endswith(
        attachment.sha256
    ):
        raise DocumentError(
            "attachment_integrity_failed", "The attachment storage key is not valid.", 409
        )
    path = evidence_dir() / attachment.storage_key
    if not path.is_file():
        raise DocumentError("attachment_file_missing", "The attachment file is missing.", 404)
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != attachment.sha256:
        raise DocumentError(
            "attachment_integrity_failed",
            "The stored file no longer matches its recorded sha256; it was changed.",
            409,
        )
    return attachment, content


def attachment_summary(attachment: Attachment) -> dict:
    """The fields a list or detail shows for an attachment (hash included)."""
    return {
        "id": attachment.id,
        "company_id": attachment.company_id,
        "filename": attachment.filename,
        "content_type": attachment.content_type,
        "size_bytes": attachment.size_bytes,
        "sha256": attachment.sha256,
        "uploaded_by": attachment.uploaded_by,
        "uploaded_at": attachment.uploaded_at,
    }
