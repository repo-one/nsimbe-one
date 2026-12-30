"""Shared fixtures and helpers for the Day 9 P3 tests (evidence, control tests, findings,
compliance). No tests in this module. Every test runs on a temp database (the Day 2 `world`
template) and a temp evidence directory; no bar figure is used (all values are arbitrary)."""

import base64
from datetime import date

import pytest
from sqlalchemy import select

from app.engines.audit.log import entity_trail
from app.models import AuditLog, ControlRegister, FinancialPeriod

PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
CSV = b"a,b\n1,2\n"
TXT = "plain text é\n".encode()


@pytest.fixture
def evidence_dir(tmp_path, monkeypatch):
    path = tmp_path / "evidence"
    monkeypatch.setenv("NSIMBE_EVIDENCE_DIR", str(path))
    return path


def b64(content: bytes) -> str:
    return base64.b64encode(content).decode("ascii")


def upload(
    world,
    evidence_dir,
    content=PDF,
    *,
    name="report.pdf",
    ctype="application/pdf",
    company="MCUK",
    user="hannah.doyle",
):
    from app.engines.controls.evidence import store_attachment

    return store_attachment(
        world.session,
        world.user_ids[user],
        world.company_ids[company],
        filename=name,
        content_type=ctype,
        content_base64=b64(content),
    )


def make_control(world, code="KEY-1", company="MCUK", *, manual=True, category="key", **extra):
    control = ControlRegister(
        company_id=world.company_ids[company],
        code=code,
        name=f"Control {code}",
        pass_condition="A reviewer re-performs the control and finds no exception.",
        control_type="manual" if manual else "automated",
        category=category,
        evaluator=None if manual else "suspense_cleared",
        parameters="{}",
        owner_role_code="FC",
        frequency="monthly",
        risk="Synthetic test risk.",
        sort_order=1,
        **extra,
    )
    world.session.add(control)
    world.session.flush()
    return control


def period_for(world, company="MCUK", year=2026, month=11) -> FinancialPeriod:
    return world.session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == world.company_ids[company],
            FinancialPeriod.start_date == date(year, month, 1),
        )
    ).one()


def audit_actions(world, entity_type, entity_id) -> list[str]:
    """The audit actions recorded for one entity, oldest first."""
    return [row.action for row in entity_trail(world.session, entity_type, entity_id)]


def all_audit(world) -> list[AuditLog]:
    return list(world.session.scalars(select(AuditLog).order_by(AuditLog.id)))


def raises(error_code, status, call, *args, **kwargs):
    from app.engines.errors import DocumentError

    with pytest.raises(DocumentError) as caught:
        call(*args, **kwargs)
    assert caught.value.code == error_code
    assert caught.value.http_status == status
    return caught.value
