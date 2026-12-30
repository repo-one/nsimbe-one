"""Day 9 P4: the role x permission matrix and effective access per user and company (AC8). The
matrix equals the grants of the access modules; effective access equals what the role assignments
of the seed give (computed here from `people.USERS` and the grant tables, not from the code under
test) and what `load_access` (the code the API uses) resolves."""

from datetime import timedelta

import access_world
import pytest
from sqlalchemy import select, update

from app.demo_data import (
    access,
    day3_access,
    day4_access,
    day5_access,
    day6_access,
    day7_access,
    day8_access,
    gl_access,
    people,
)
from app.engines.access.matrix import (
    access_context,
    effective_access,
    role_permission_matrix,
)
from app.models import Role, User, UserRole
from app.permissions.access import today

seeded_template = access_world.seeded_template
seeded = access_world.seeded
seeded_readonly = access_world.seeded_readonly

GRANT_TABLES = (
    access.ROLE_PERMISSIONS,
    gl_access.GL_ROLE_PERMISSIONS,
    day3_access.DAY3_ROLE_PERMISSIONS,
    day4_access.DAY4_ROLE_PERMISSIONS,
    day5_access.DAY5_ROLE_PERMISSIONS,
    day6_access.DAY6_ROLE_PERMISSIONS,
    day7_access.DAY7_ROLE_PERMISSIONS,
    day8_access.DAY8_ROLE_PERMISSIONS,
)
DAY9_MODULES = ("audit", "controls", "periods", "findings", "compliance", "access", "backups")
GROUP_SCOPE_ROLES = {row["code"] for row in access.ROLES if row["allows_group_scope"]}
COMPANIES = ("MCUK", "MIEG", "MPME")


def static_grants() -> dict[str, set[str]]:
    grants: dict[str, set[str]] = {row["code"]: set() for row in access.ROLES}
    for table in GRANT_TABLES:
        for role, codes in table.items():
            grants[role].update(codes)
    return grants


def by_key(rows):
    return {(r.username, r.company_code): r for r in rows}


# ---- role x permission -------------------------------------------------------------------


def test_the_matrix_lists_every_role_and_permission_of_the_seed(seeded_readonly):
    matrix = role_permission_matrix(seeded_readonly.session)
    assert [code for code, _name in matrix.roles] == sorted(row["code"] for row in access.ROLES)
    assert [name for _code, name in matrix.roles] == [
        next(r["name"] for r in access.ROLES if r["code"] == code) for code, _n in matrix.roles
    ]
    codes = [code for code, _module in matrix.permissions]
    assert codes == sorted(codes)
    assert len(codes) == len(set(codes))


def test_the_matrix_equals_the_grants_of_the_access_modules(seeded_readonly):
    """Every grant of the day 1-8 modules is in the matrix and nothing else is, apart from the
    Day 9 permissions (granted by the Day 9 seed module, not by these tables)."""
    matrix = role_permission_matrix(seeded_readonly.session)
    expected = static_grants()
    static_codes = set().union(*expected.values())
    for role, codes in expected.items():
        held = set(matrix.grants[role])
        assert codes <= held, (role, codes - held)
        extra = held - codes
        assert all(code.split(".")[0] in DAY9_MODULES for code in extra), (role, extra)
        assert not extra & static_codes, (role, extra & static_codes)


def test_holds_and_roles_with_agree_with_the_grants(seeded_readonly):
    matrix = role_permission_matrix(seeded_readonly.session)
    assert matrix.holds("FC", "gl.journals.approve")
    assert not matrix.holds("FM", "gl.journals.approve")
    assert not matrix.holds("NO_SUCH_ROLE", "gl.journals.approve")
    assert matrix.roles_with("gl.journals.approve") == ["FC", "FD", "GROUP_FD"]
    assert matrix.roles_with("no.such.permission") == []


# ---- effective access ---------------------------------------------------------------------


def expected_permissions(row, company_code) -> set[str]:
    if row["role_company_code"] not in (company_code, None):
        return set()
    if row["role_company_code"] is None and row["role_code"] not in GROUP_SCOPE_ROLES:
        return set()
    return set(static_grants()[row["role_code"]])


def test_effective_access_equals_the_seeded_assignments(seeded_readonly):
    rows = by_key(effective_access(seeded_readonly.session))
    matrix = role_permission_matrix(seeded_readonly.session)
    checked = 0
    for person in people.USERS:
        for company in COMPANIES:
            expected = expected_permissions(person, company)
            key = (person["username"], company)
            if not expected:
                assert key not in rows, key
                continue
            row = rows[key]
            assert row.roles == (person["role_code"],)
            got = {
                code for code in row.permissions if code in set().union(*static_grants().values())
            }
            assert got == expected, key
            for code, roles in row.permission_roles.items():
                assert roles == (person["role_code"],)
                assert matrix.holds(person["role_code"], code)
            checked += 1
    assert checked >= len(people.USERS)


def test_effective_access_matches_load_access_for_every_user_and_company(seeded_readonly):
    s = seeded_readonly
    rows = by_key(effective_access(s.session))
    for user in s.session.scalars(select(User)):
        ctx = access_context(s.session, user)
        for company, company_id in s.company_ids.items():
            key = (user.username, company)
            if not ctx.can_access(company_id):
                assert key not in rows
                continue
            assert rows[key].permissions == ctx.permissions_for(company_id), key


def test_a_group_scope_user_has_access_in_every_company(seeded_readonly):
    rows = by_key(effective_access(seeded_readonly.session))
    for company in COMPANIES:
        row = rows[("nicholas.ashdown", company)]
        assert row.roles == ("GROUP_FD",)
        assert "gl.journals.approve" in row.permission_roles
    assert ("alison.crowther", "MIEG") not in rows
    assert ("alison.crowther", "MCUK") in rows


def test_the_company_filter(seeded_readonly):
    s = seeded_readonly
    rows = effective_access(s.session, s.company_ids["MIEG"])
    assert {r.company_code for r in rows} == {"MIEG"}
    users = {r.username for r in rows}
    assert "matthias.richter" in users and "nicholas.ashdown" in users
    assert "alison.crowther" not in users


def test_rows_are_ordered_by_username_then_company(seeded_readonly):
    rows = effective_access(seeded_readonly.session)
    keys = [(r.username, r.company_code) for r in rows]
    assert keys == sorted(keys)


def test_permission_roles_name_each_role_that_gives_the_permission(seeded):
    s = seeded
    role = s.session.scalars(select(Role).where(Role.code == "FC")).one()
    s.session.add(
        UserRole(
            user_id=s.uid("alison.crowther"),
            role_id=role.id,
            company_id=s.company_ids["MCUK"],
            valid_from=today() - timedelta(days=1),
        )
    )
    s.session.flush()
    row = by_key(effective_access(s.session))[("alison.crowther", "MCUK")]
    assert row.roles == ("FC", "FD")
    assert row.permission_roles["gl.journals.approve"] == ("FC", "FD")
    assert row.permission_roles["budgets.approve"] == ("FD",)  # only the FD role gives it


def test_inactive_users_are_left_out_unless_asked_for(seeded):
    s = seeded
    s.session.execute(
        update(User).where(User.username == "alison.crowther").values(is_active=False)
    )
    assert ("alison.crowther", "MCUK") not in by_key(effective_access(s.session))
    assert ("alison.crowther", "MCUK") in by_key(effective_access(s.session, active_only=False))


@pytest.mark.parametrize("offset", [1, 0])
def test_assignments_are_judged_against_today(seeded, offset):
    s = seeded
    s.session.execute(
        update(UserRole)
        .where(UserRole.user_id == s.uid("alison.crowther"))
        .values(valid_from=today() + timedelta(days=offset))
    )
    rows = by_key(effective_access(s.session))
    assert (("alison.crowther", "MCUK") in rows) is (offset == 0)


def test_a_user_with_no_assignment_has_no_rows(seeded):
    s = seeded
    s.session.execute(UserRole.__table__.delete().where(UserRole.user_id == s.uid("callum.reid")))
    assert [r for r in effective_access(s.session) if r.username == "callum.reid"] == []
