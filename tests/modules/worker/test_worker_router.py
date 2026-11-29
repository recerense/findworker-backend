import uuid

import pytest
from fastapi.testclient import TestClient

from app.db.session import get_db
from app.main import app
from app.modules.auth.models import AccountType
from app.modules.catalog.models import ServiceCategory
from app.modules.worker.models import WorkerProfile
from app.modules.worker.router import get_current_worker, get_current_worker_account


@pytest.fixture
def worker_api_context(db_session, worker_account):
    profile = WorkerProfile(
        account_id=worker_account.id,
        full_name="Router Worker",
        experience_years=2,
    )
    db_session.add(profile)
    db_session.flush()
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_worker] = lambda: worker_account
    app.dependency_overrides[get_current_worker_account] = lambda: worker_account
    try:
        yield TestClient(app), worker_account, profile
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_worker, None)
        app.dependency_overrides.pop(get_current_worker_account, None)


def test_get_worker_profile(worker_api_context):
    client, account, profile = worker_api_context
    response = client.get("/api/v1/worker/profile")
    assert response.status_code == 200
    assert response.json()["id"] == str(profile.id)


def test_edit_worker_profile(worker_api_context):
    client, _, _ = worker_api_context
    response = client.put("/api/v1/worker/profile", json={"full_name": "New Name"})
    assert response.status_code == 200
    assert response.json()["full_name"] == "New Name"


def test_delete_worker_profile_deactivates_profile(worker_api_context):
    client, _, profile = worker_api_context
    response = client.delete("/api/v1/worker/profile")
    assert response.status_code == 204
    assert profile.is_active is False


def test_get_and_set_worker_categories(worker_api_context, db_session):
    client, _, profile = worker_api_context
    category = ServiceCategory(name="Router Electrical", slug=f"router-electrical-{uuid.uuid4()}")
    db_session.add(category)
    db_session.flush()

    response = client.put("/api/v1/worker/categories", json={"category_ids": [str(category.id)]})
    assert response.status_code == 200
    assert response.json()[0]["id"] == str(category.id)
    assert client.get("/api/v1/worker/categories").status_code == 200


def test_set_worker_categories_rejects_unknown_id(worker_api_context):
    client, _, _ = worker_api_context
    response = client.put(
        "/api/v1/worker/categories", json={"category_ids": [str(uuid.uuid4())]}
    )
    assert response.status_code == 400


def test_get_and_set_worker_skills(worker_api_context):
    client, _, _ = worker_api_context
    response = client.put("/api/v1/worker/skills", json={"skills": [" Wiring ", "wiring", "Repairs"]})
    assert response.status_code == 200
    assert response.json()["skills"] == ["Wiring", "Repairs"]
    assert client.get("/api/v1/worker/skills").json()["skills"] == ["Wiring", "Repairs"]


def test_get_availability_defaults_when_missing(worker_api_context):
    client, _, _ = worker_api_context
    response = client.get("/api/v1/worker/availability")
    assert response.status_code == 200
    assert response.json() == {"is_available": True, "weekly_schedule": []}


def test_set_and_patch_availability(worker_api_context):
    client, _, _ = worker_api_context
    schedule = [{"day": "monday", "is_working": True, "start_time": "09:00:00", "end_time": "17:00:00"}]
    response = client.put(
        "/api/v1/worker/availability",
        json={"is_available": True, "weekly_schedule": schedule},
    )
    assert response.status_code == 200
    assert response.json()["weekly_schedule"][0]["day"] == "monday"

    response = client.patch(
        "/api/v1/worker/availability/status", json={"is_available": False}
    )
    assert response.status_code == 200
    assert response.json()["is_available"] is False


def test_get_pricing_returns_404_when_not_configured(worker_api_context):
    client, _, _ = worker_api_context
    response = client.get("/api/v1/worker/pricing")
    assert response.status_code == 404


def test_set_and_get_pricing(worker_api_context):
    client, _, _ = worker_api_context
    response = client.put(
        "/api/v1/worker/pricing",
        json={"pricing_type": "hourly", "amount": 300, "currency": "inr", "notes": "Standard"},
    )
    assert response.status_code == 200
    assert response.json()["currency"] == "INR"
    assert client.get("/api/v1/worker/pricing").status_code == 200


def test_worker_profile_create_rejects_duplicate(worker_api_context):
    client, _, _ = worker_api_context
    response = client.post(
        "/api/v1/worker/profile", json={"full_name": "Duplicate Worker"}
    )
    assert response.status_code == 409
