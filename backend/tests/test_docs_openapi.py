"""The committed OpenAPI document must match the live app and cover the plan's contract."""

import importlib.util
import json
import re
from pathlib import Path

from api_factories import (
    DAY3_ROUTES,
    DAY4_ROUTES,
    DAY5_ROUTES,
    DAY6_ROUTES,
    DAY7_ROUTES,
    DAY8_ROUTES,
    DAY9_ROUTES,
)

from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
OPENAPI_FILE = REPO_ROOT / "docs" / "api" / "openapi.json"
PLAN_FILES = (
    REPO_ROOT / "docs" / "architecture" / "day-01-plan.md",
    REPO_ROOT / "docs" / "architecture" / "day-02-plan.md",
)
EXPORT_SCRIPT = REPO_ROOT / "scripts" / "export_openapi.py"
API_PREFIX = "/api/v1"
REGENERATE = r"backend\.venv\Scripts\python scripts\export_openapi.py"


def _plan_contract() -> set[tuple[str, str]]:
    """(METHOD, normalised path) for every row of the plan's API contract table."""
    pairs = set()
    for plan_file in PLAN_FILES:
        for line in plan_file.read_text(encoding="utf-8").splitlines():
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
    # Day 1 table: 12 endpoints; Day 2 table: 13 (the same path may appear once per method).
    assert len(contract) == 25, f"expected 25 endpoints in the plan tables, parsed {len(contract)}"
    spec = json.loads(OPENAPI_FILE.read_text(encoding="utf-8"))
    missing = sorted(contract - _spec_operations(spec))
    assert not missing, f"plan endpoints missing from docs/api/openapi.json: {missing}"


def test_spec_has_no_endpoint_outside_the_plan_contract():
    spec = json.loads(OPENAPI_FILE.read_text(encoding="utf-8"))
    day3 = {(method, re.sub(r"\{[^}]*\}", "{}", API_PREFIX + path)) for method, path in DAY3_ROUTES}
    day4 = {(method, re.sub(r"\{[^}]*\}", "{}", API_PREFIX + path)) for method, path in DAY4_ROUTES}
    day5 = {(method, re.sub(r"\{[^}]*\}", "{}", API_PREFIX + path)) for method, path in DAY5_ROUTES}
    day6 = {(method, re.sub(r"\{[^}]*\}", "{}", API_PREFIX + path)) for method, path in DAY6_ROUTES}
    day7 = {(method, re.sub(r"\{[^}]*\}", "{}", API_PREFIX + path)) for method, path in DAY7_ROUTES}
    day8 = {(method, re.sub(r"\{[^}]*\}", "{}", API_PREFIX + path)) for method, path in DAY8_ROUTES}
    day9 = {(method, re.sub(r"\{[^}]*\}", "{}", API_PREFIX + path)) for method, path in DAY9_ROUTES}
    extra = sorted(
        _spec_operations(spec) - _plan_contract() - day3 - day4 - day5 - day6 - day7 - day8 - day9
    )
    assert not extra, f"endpoints in the spec but not in the plan table: {extra}"
