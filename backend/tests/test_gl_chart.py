"""The chart of accounts against the bar's CONVENTIONS s.8 table, parsed at test time."""

import re
from pathlib import Path

import pytest
from sqlalchemy import select

from app.demo_data.gl_reference import (
    BAR_CHART_OF_ACCOUNTS,
    CHART_OF_ACCOUNTS,
    DAY4_BANK_ACCOUNTS,
    PROJECTS,
)
from app.models import ChartOfAccount, Company, Project

CONVENTIONS = (
    Path(__file__).resolve().parents[2] / "docs" / "financial-rules" / "bar" / "CONVENTIONS.md"
)

import gl_world  # noqa: E402

world_template = gl_world.world_template
world = gl_world.world
TYPE_MAP = {
    "Asset": "asset",
    "Liability": "liability",
    "Equity": "equity",
    "Income": "income",
    "Cost of sales": "cost_of_sales",
    "Expense": "expense",
    "Finance": "finance",
}


def bar_accounts() -> list[dict]:
    text = CONVENTIONS.read_text(encoding="utf-8")
    section = text.split("## 8. Chart of accounts", 1)[1].split("\n## ", 1)[0]
    accounts = []
    for row in section.splitlines():
        cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
        if len(cells) != 4 or not re.fullmatch(r"\d{4}", cells[0]):
            continue
        code, name_cell, type_cell, side = cells
        name = name_cell.split(" (", 1)[0]
        contra = "(contra)" in type_cell
        base_type = type_cell.replace(" (contra)", "")
        accounts.append(
            {
                "code": code,
                "name": name,
                "account_type": TYPE_MAP[base_type],
                "normal_side": side,
                "is_contra": contra,
            }
        )
    return accounts


def test_the_bar_table_was_parsed():
    assert len(bar_accounts()) == 33


BANK_GL_CODES = ("1011", "1012", "1021", "1022", "1030", "1031", "1040")


def _basic(row: dict) -> dict:
    return {key: row[key] for key in ("code", "name", "account_type", "normal_side", "is_contra")}


def test_reference_data_matches_the_bar_exactly():
    """The 33 bar accounts (codes, names, types, sides) are untouched; Day 4 only adds to them."""
    bar = [_basic(row) for row in BAR_CHART_OF_ACCOUNTS]
    assert sorted(bar, key=lambda row: row["code"]) == bar_accounts()
    in_chart = {row["code"]: _basic(row) for row in CHART_OF_ACCOUNTS}
    assert all(in_chart[row["code"]] == row for row in bar_accounts())
    assert [row["code"] for row in CHART_OF_ACCOUNTS] == sorted(
        row["code"] for row in CHART_OF_ACCOUNTS
    )


def test_the_chart_holds_the_33_bar_accounts_plus_the_7_day4_bank_accounts_and_2_day5():
    assert len(CHART_OF_ACCOUNTS) == 46  # 33 bar + 7 bank + 1300, 2300 + 2240, 6200-6220 (Day 7)
    assert tuple(row["code"] for row in DAY4_BANK_ACCOUNTS) == BANK_GL_CODES
    assert not {row["code"] for row in bar_accounts()} & set(BANK_GL_CODES)
    for row in DAY4_BANK_ACCOUNTS:
        assert (row["account_type"], row["normal_side"], row["is_contra"]) == ("asset", "Dr", False)
        assert row["control_type"] is None
    assert {row["code"]: row["name"] for row in DAY4_BANK_ACCOUNTS} == {
        "1011": "Bank – GBP payroll account",
        "1012": "Bank – GBP deposit account",
        "1021": "Bank – EUR payroll account",
        "1022": "Bank – EUR deposit account",
        "1030": "Bank – AED operating account",
        "1031": "Bank – AED payroll account",
        "1040": "Bank – USD account",
    }


def test_inserted_rows_match_the_bar(world):
    rows = world.session.scalars(select(ChartOfAccount).order_by(ChartOfAccount.code)).all()
    inserted = [
        {
            "code": row.code,
            "name": row.name,
            "account_type": row.account_type,
            "normal_side": row.normal_side,
            "is_contra": row.is_contra,
        }
        for row in rows
    ]
    assert len(inserted) == 46
    by_code = {row["code"]: row for row in inserted}
    assert [by_code[row["code"]] for row in bar_accounts()] == bar_accounts()
    assert sorted(set(by_code) - {row["code"] for row in bar_accounts()}) == sorted(
        (*BANK_GL_CODES, "1300", "2300", "2240", "6200", "6210", "6220")  # Day 7: 4 accounts
    )
    assert all(row.is_active for row in rows)


def test_control_accounts_and_descriptions(world):
    by_code = {row.code: row for row in world.session.scalars(select(ChartOfAccount))}
    controls = {code: row.control_type for code, row in by_code.items() if row.control_type}
    assert controls == {"1100": "customer", "2100": "supplier"}
    assert [code for code, row in by_code.items() if row.is_contra] == ["1510"]
    assert by_code["1110"].name == "Contract asset – retentions"
    assert "IFRS 15.107" in by_code["1110"].description


def test_the_twelve_projects(world):
    rows = world.session.execute(
        select(
            Project.code,
            Project.name,
            Company.code,
            Project.location,
            Project.project_type,
            Project.currency_code,
        )
        .join(Company, Company.id == Project.company_id)
        .order_by(Project.id)
    ).all()
    assert [tuple(row) for row in rows] == list(PROJECTS)
    assert len(rows) == 12
    codes = {row[0]: row[2] for row in rows}
    assert {codes[c] for c in ("LCT", "TIU", "BTH", "CBE")} == {"MCUK"}
    assert dict((row[0], row[5]) for row in rows)["CBE"] is None


@pytest.mark.parametrize("code", ["12345", "ABCD", "123"])
def test_account_code_must_be_four_digits(world, code):
    from sqlalchemy.exc import IntegrityError

    world.session.add(
        ChartOfAccount(code=code, name=f"Bad {code}", account_type="asset", normal_side="Dr")
    )
    with pytest.raises(IntegrityError):
        world.session.flush()
    world.session.rollback()
