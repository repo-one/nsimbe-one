from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.main import create_app


def test_health_reports_database_ok_and_migration_revision(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    # Empty migrated DB (no seed): seed_version and demo_date are null.
    assert response.json() == {
        "status": "ok",
        "database": "ok",
        "migration_revision": "0004_day4_banking_reconciliation",
        "seed_version": None,
        "demo_date": None,
        "data_classification": "synthetic",
    }


def test_health_reports_503_when_database_unreachable():
    class BrokenSession(Session):
        def execute(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("unreachable"))

    application = create_app()
    application.dependency_overrides[get_db] = lambda: BrokenSession()
    response = TestClient(application).get("/api/v1/health")
    assert response.status_code == 503
    assert response.json()["database"] == "unreachable"
