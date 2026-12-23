"""The committed OpenAPI document must match the live app and cover the plan's contract."""

import importlib.util
import json
import re
from pathlib import Path

from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
OPENAPI_FILE = REPO_ROOT / "docs" / "api" / "openapi.json"
PLAN_FILE = REPO_ROOT / "docs" / "architecture" / "day-01-plan.md"
EXPORT_SCRIPT = REPO_ROOT / "scripts" / "export_openapi.py"
API_PREFIX = "/api/v1"
REGENERATE = r"backend\.venv\Scripts\python scripts\export_openapi.py"


def _plan_contract() -> set[tuple[str, str]]:
    """(METHOD, normalised path) for every row of the plan's API contract table."""
    pairs = set()
    for line in PLAN_FILE.read_text(encoding="utf-8").splitlines():
        match = re.match(r"\|\s*(GET|POST|PUT|PATCH|DELETE)\s+(/[^\s?|]*)", line)
        if match:
            method, path = match.groups()
            pairs.add((method, re.sub(r"\{[^}]*\}", "{}", API_PREFIX + path)))
    return pairs


def _spec_operations(spec: dict) -> set[tuple[str, str]]:
    return {
        (method.upper(), re.sub(r"\{[^}]*\}", "{}", path))
        for path, item in spec["paths"].items()
        for method in item
    }


def test_committed_openapi_equals_live_app():
    committed = json.loads(OPENAPI_FILE.read_text(encoding="utf-8"))
    assert committed == create_app().openapi(), f"docs/api/openapi.json is stale; run {REGENERATE}"


def test_committed_openapi_is_exactly_what_the_export_script_writes():
    spec = importlib.util.spec_from_file_location("export_openapi", EXPORT_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert OPENAPI_FILE.read_text(encoding="utf-8") == module.render_openapi(), (
        f"docs/api/openapi.json differs from the export format; run {REGENERATE}"
    )


def test_every_contract_endpoint_in_the_plan_is_in_the_spec():
    contract = _plan_contract()
    assert len(contract) == 12, f"expected 12 endpoints in the plan table, parsed {len(contract)}"
    spec = json.loads(OPENAPI_FILE.read_text(encoding="utf-8"))
    missing = sorted(contract - _spec_operations(spec))
    assert not missing, f"plan endpoints missing from docs/api/openapi.json: {missing}"


def test_spec_has_no_endpoint_outside_the_plan_contract():
    spec = json.loads(OPENAPI_FILE.read_text(encoding="utf-8"))
    extra = sorted(_spec_operations(spec) - _plan_contract())
    assert not extra, f"endpoints in the spec but not in the plan table: {extra}"
