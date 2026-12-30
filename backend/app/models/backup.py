"""Day 9 backup history (migration 0009, docs/architecture/day-09-plan.md, decision D12).

One row per backup file. The identity columns (file, size, hash, Alembic revision, table counts,
ledger fingerprint, creator, time) are frozen by trigger; only the verify columns change, once and
only from `not_verified`; a row is never deleted. A backup is shown as recoverable only after a
verification (a restore into a temporary database, compared) has set `verified`.
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utc_now
from app.models.checks import not_blank, values_in

VERIFY_STATUSES = ("not_verified", "verified", "failed")


class BackupHistory(Base):
    __tablename__ = "backup_history"
    __table_args__ = (
        UniqueConstraint("file_name"),
        CheckConstraint(values_in("verify_status", VERIFY_STATUSES), name="verify_status_values"),
        CheckConstraint(not_blank("file_name"), name="file_name_not_blank"),
        CheckConstraint("size_bytes > 0", name="size_positive"),
        CheckConstraint("length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'", name="sha256_hex"),
        CheckConstraint(not_blank("alembic_revision"), name="alembic_revision_not_blank"),
        CheckConstraint(
            "CASE WHEN json_valid(table_counts) THEN json_type(table_counts) = 'object' ELSE 0 END",
            name="table_counts_json",
        ),
        CheckConstraint(
            "(verify_status = 'not_verified') = (verified_by IS NULL AND verified_at IS NULL)",
            name="verified_has_who",
        ),
        CheckConstraint(
            "(verified_by IS NULL) = (verified_at IS NULL)", name="verifier_and_time_together"
        ),
        Index("ix_backup_history_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    file_name: Mapped[str] = mapped_column(String(255))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    alembic_revision: Mapped[str] = mapped_column(String(100))
    table_counts: Mapped[str] = mapped_column(Text)
    ledger_fingerprint: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    verify_status: Mapped[str] = mapped_column(
        String(12), default="not_verified", server_default="not_verified"
    )
    verified_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    verified_at: Mapped[datetime | None]
    verify_detail: Mapped[str | None] = mapped_column(Text)
