import pytest
from api_factories import login_as, populate

API = "/api/v1"
NOT_FOUND = {"detail": {"code": "not_found", "message": "The requested resource was not found."}}


@pytest.fixture
def world(db_session):
    return populate(db_session)


def test_entity_user_sees_only_their_company(client, world):
    login_as(client, "mcuk.fc")
    companies = client.get(f"{API}/companies").json()
    assert [c["code"] for c in companies] == ["MCUK"]


def test_other_company_is_404_on_every_company_scoped_endpoint(client, world):
    login_as(client, "mcuk.fc")
    mieg = world.companies["MIEG"]
    for url in (
        f"{API}/companies/{mieg}",
        f"{API}/companies/{mieg}/cost-centres",
        f"{API}/financial-periods?company_id={mieg}",
        f"{API}/departments?company_id={mieg}",
        f"{API}/users?company_id={mieg}",
    ):
        response = client.get(url)
        assert response.status_code == 404, url
        assert response.json() == NOT_FOUND


def test_nonexistent_company_is_indistinguishable_from_inaccessible(client, world):
    login_as(client, "mcuk.fc")
    for url in (f"{API}/companies/99999", f"{API}/companies/99999/cost-centres"):
        response = client.get(url)
        assert response.status_code == 404
        assert response.json() == NOT_FOUND


def test_departments_list_only_accessible_cost_centres(client, world):
    login_as(client, "mcuk.fc")
    departments = client.get(f"{API}/departments").json()
    centres = [cc for d in departments for cc in d["cost_centres"]]
    assert {cc["code"] for cc in centres} == {"MCUK-FIN-100", "MCUK-OPS-100"}
    assert {cc["company_id"] for cc in centres} == {world.companies["MCUK"]}
    assert len(departments) == 4  # every department is listed, even without visible cost centres


def test_group_scope_user_sees_everything(client, world):
    me = login_as(client, "group.fd").json()
    assert me["has_group_scope"] is True
    assert me["accessible_company_ids"] == sorted(world.companies.values())
    assert [c["code"] for c in client.get(f"{API}/companies").json()] == ["MCUK", "MIEG", "MPME"]
    assert client.get(f"{API}/companies/{world.companies['MPME']}/cost-centres").status_code == 200
    centres = [
        cc["code"] for d in client.get(f"{API}/departments").json() for cc in d["cost_centres"]
    ]
    assert len(centres) == 4


@pytest.mark.parametrize("url", ["/users", "/roles"])
@pytest.mark.parametrize(
    ("username", "status"),
    [
        ("mcuk.pm", 403),
        ("mieg.ap", 403),
        ("mpme.fm", 403),
        ("mcuk.fc", 200),
        ("mieg.fd", 200),
        ("group.fd", 200),
        ("sys.admin", 200),
    ],
)
def test_users_and_roles_permission(client, world, url, username, status):
    login_as(client, username)
    response = client.get(f"{API}{url}")
    assert response.status_code == status
    if status == 403:
        assert response.json() == {
            "detail": {
                "code": "forbidden",
                "message": "You do not have permission to perform this action.",
            }
        }


def test_users_scoping_for_entity_caller(client, world):
    login_as(client, "mcuk.fc")
    users = client.get(f"{API}/users").json()
    names = {u["username"] for u in users}
    assert "mieg.fd" not in names
    assert "mieg.ap" not in names
    assert "mpme.fm" not in names
    assert {"mcuk.fc", "mcuk.pm", "group.fd", "sys.admin"} <= names
    group_fd = next(u for u in users if u["username"] == "group.fd")
    assert group_fd["roles"] == [
        {"role_code": "GROUP_FD", "role_name": "Group Finance Director", "company_code": None}
    ]


def test_users_scoping_for_group_caller_and_filter(client, world):
    login_as(client, "group.fd")
    everyone = {u["username"] for u in client.get(f"{API}/users").json()}
    assert {"mieg.fd", "mieg.ap", "mpme.fm", "mcuk.fc", "group.fd", "sys.admin"} <= everyone
    mieg = client.get(f"{API}/users", params={"company_id": world.companies["MIEG"]}).json()
    # The filter is strict: group-scope users appear only when it is absent.
    assert {u["username"] for u in mieg} == {"mieg.fd", "mieg.ap"}


def test_users_filter_is_strict_for_entity_caller(client, world):
    login_as(client, "mcuk.fc")
    mcuk = client.get(f"{API}/users", params={"company_id": world.companies["MCUK"]}).json()
    names = {u["username"] for u in mcuk}
    assert {"mcuk.fc", "mcuk.pm"} <= names
    assert not names & {"mieg.fd", "mpme.fm", "former.mieg"}


def test_expired_assignment_does_not_make_a_user_visible(client, world):
    for caller, params in (("mieg.fd", {}), ("group.fd", {"company_id": world.companies["MIEG"]})):
        login_as(client, caller)
        names = {u["username"] for u in client.get(f"{API}/users", params=params).json()}
        assert "former.mieg" not in names, caller
    login_as(client, "group.fd")
    names = {u["username"] for u in client.get(f"{API}/users").json()}
    assert "former.mieg" in names  # visible only through its home company (MPME)


def test_users_hide_roles_held_in_inaccessible_companies(client, world):
    login_as(client, "mieg.fd")
    users = client.get(f"{API}/users").json()
    assert "mcuk.fc" not in {u["username"] for u in users}
    for user in users:
        assert all(r["company_code"] in (None, "MIEG") for r in user["roles"])


def _counts(client):
    return {r["code"]: r["user_count"] for r in client.get(f"{API}/roles").json()}


def test_role_user_count_matches_the_users_the_caller_sees(client, world):
    login_as(client, "mieg.fd")
    counts = _counts(client)
    assert counts["FC"] == 0  # FC holders are MCUK users, hidden from MIEG
    assert counts["FD"] == 1
    assert counts["GROUP_FD"] == 0  # the group FD is homed in MCUK and is not visible here
    login_as(client, "mcuk.fc")
    counts = _counts(client)
    assert counts["GROUP_FD"] == 1
    assert counts["FC"] == 2  # mcuk.fc and inactive.user
    login_as(client, "group.fd")
    assert _counts(client)["FC"] == 2


def test_expired_role_assignment_grants_nothing(client, world):
    login_as(client, "expired.user")
    for url in ("/companies", "/departments", "/currencies", "/users", "/roles"):
        assert client.get(f"{API}{url}").status_code == 403
    login_as(client, "mcuk.fc")
    users = {u["username"]: u for u in client.get(f"{API}/users").json()}
    assert users["expired.user"]["roles"] == []


def test_null_company_assignment_of_non_group_role_grants_nothing(client, world):
    me = login_as(client, "bad.scope.only").json()
    assert me["has_group_scope"] is False
    assert me["accessible_company_ids"] == []
    assert me["permissions"] == []
    assert me["roles"] == []
    for url in ("/companies", "/users", "/roles", "/departments", "/currencies"):
        assert client.get(f"{API}{url}").status_code == 403


def test_null_company_non_group_role_does_not_widen_entity_access(client, world):
    me = login_as(client, "bad.scope").json()
    assert me["has_group_scope"] is False
    assert me["accessible_company_ids"] == [world.companies["MCUK"]]
    assert [r["role_code"] for r in me["roles"]] == ["EMPLOYEE"]
    assert "users.read" not in me["permissions"]  # FC permissions are ignored with the role
    assert [c["code"] for c in client.get(f"{API}/companies").json()] == ["MCUK"]
    for other in ("MIEG", "MPME"):
        assert client.get(f"{API}/companies/{world.companies[other]}").status_code == 404
        url = f"{API}/financial-periods?company_id={world.companies[other]}"
        assert client.get(url).status_code == 404


def test_null_company_non_group_role_is_not_a_group_scope_user(client, world):
    login_as(client, "group.fd")
    users = {u["username"]: u for u in client.get(f"{API}/users").json()}
    assert users["bad.scope.only"]["roles"] == []
    assert [r["role_code"] for r in users["bad.scope"]["roles"]] == ["EMPLOYEE"]
    assert users["group.fd"]["roles"][0]["company_code"] is None  # a real group-scope role
    assert _counts(client)["FC"] == 2  # the two NULL-company FC assignments are not counted


@pytest.mark.parametrize(
    "url",
    [
        "/companies",
        "/companies/{mcuk}",
        "/companies/{mcuk}/cost-centres",
        "/departments",
        "/financial-periods?company_id={mcuk}",
        "/currencies",
        "/users",
        "/roles",
    ],
)
def test_role_without_the_permission_gets_403(client, world, url):
    login_as(client, "no.access")
    response = client.get(API + url.format(mcuk=world.companies["MCUK"]))
    assert response.status_code == 403
    assert response.json() == {
        "detail": {
            "code": "forbidden",
            "message": "You do not have permission to perform this action.",
        }
    }


def test_unmatched_api_path_uses_the_contract_404_shape(client, world):
    response = client.get(f"{API}/no-such-endpoint")
    assert response.status_code == 404
    assert response.json() == NOT_FOUND
