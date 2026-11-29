import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.db.session import get_db
from app.main import app
from app.modules.jobs.router import get_current_worker_profile
from app.modules.jobs.models import JobApplicationStatus, JobRequestStatus
from app.modules.worker.models import WorkerProfile


@pytest.fixture
def jobs_api_context(db_session, worker_account):
    worker = WorkerProfile(
        account_id=worker_account.id,
        full_name="Jobs API Worker",
        experience_years=1,
    )
    db_session.add(worker)
    db_session.flush()
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_worker_profile] = lambda: worker
    try:
        yield TestClient(app), worker
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_worker_profile, None)


def test_list_nearby_jobs_endpoint(jobs_api_context, monkeypatch):
    client, _ = jobs_api_context
    from app.modules.jobs import router as jobs_router_module
    monkeypatch.setattr(
        jobs_router_module.services,
        "get_nearby_job_requests",
        lambda **kwargs: {"items": [], "total": 0, "page": 1, "page_size": 20, "total_pages": 0},
    )
    response = client.get("/api/v1/worker/requests?latitude=10&longitude=76")
    assert response.status_code == 200
    assert response.json()["total"] == 0


def test_list_nearby_jobs_rejects_invalid_coordinates(jobs_api_context):
    client, _ = jobs_api_context
    response = client.get("/api/v1/worker/requests?latitude=91&longitude=76")
    assert response.status_code == 422


def test_job_details_endpoint_returns_404_when_service_returns_none(jobs_api_context, monkeypatch):
    client, _ = jobs_api_context
    from app.modules.jobs import router as jobs_router_module
    monkeypatch.setattr(jobs_router_module.services, "get_job_request_details", lambda **kwargs: None)
    response = client.get(f"/api/v1/worker/requests/{uuid.uuid4()}?latitude=10&longitude=76")
    assert response.status_code == 404


def test_apply_endpoint_returns_created_response(jobs_api_context, monkeypatch):
    client, worker = jobs_api_context
    from app.modules.jobs import router as jobs_router_module
    application = SimpleNamespace(
        id=uuid.uuid4(), job_request_id=uuid.uuid4(), worker_id=worker.id,
        status=JobApplicationStatus.PENDING, created_at=datetime.now(timezone.utc),
        responded_at=None,
    )
    monkeypatch.setattr(jobs_router_module.services, "apply_for_job", lambda **kwargs: application)
    response = client.post(f"/api/v1/worker/requests/{application.job_request_id}/apply")
    assert response.status_code == 201
    assert response.json()["status"] == "PENDING"


def test_accept_endpoint_returns_accepted_offer(jobs_api_context, monkeypatch):
    client, worker = jobs_api_context
    from app.modules.jobs import router as jobs_router_module
    job_id = uuid.uuid4()
    application = SimpleNamespace(
        id=uuid.uuid4(), job_request_id=job_id, worker_id=worker.id,
        status=JobApplicationStatus.ACCEPTED, created_at=datetime.now(timezone.utc),
        responded_at=datetime.now(timezone.utc),
    )
    job = SimpleNamespace(status=JobRequestStatus.ASSIGNED)
    monkeypatch.setattr(
        jobs_router_module.services, "respond_to_job_offer",
        lambda **kwargs: (application, job),
    )
    response = client.post(f"/api/v1/worker/requests/{job_id}/accept")
    assert response.status_code == 200
    assert response.json()["application"]["status"] == "ACCEPTED"
    assert response.json()["job_status"] == "ASSIGNED"


def test_reject_endpoint_returns_rejected_offer(jobs_api_context, monkeypatch):
    client, worker = jobs_api_context
    from app.modules.jobs import router as jobs_router_module
    job_id = uuid.uuid4()
    application = SimpleNamespace(
        id=uuid.uuid4(), job_request_id=job_id, worker_id=worker.id,
        status=JobApplicationStatus.REJECTED, created_at=datetime.now(timezone.utc),
        responded_at=datetime.now(timezone.utc),
    )
    job = SimpleNamespace(status=JobRequestStatus.OPEN)
    monkeypatch.setattr(
        jobs_router_module.services, "respond_to_job_offer",
        lambda **kwargs: (application, job),
    )
    response = client.post(f"/api/v1/worker/requests/{job_id}/reject")
    assert response.status_code == 200
    assert response.json()["application"]["status"] == "REJECTED"
    assert response.json()["job_status"] == "OPEN"


def test_apply_endpoint_maps_service_value_error_to_400(jobs_api_context, monkeypatch):
    client, _ = jobs_api_context
    from app.modules.jobs import router as jobs_router_module
    def fail(**kwargs):
        raise ValueError("You have already applied for this job.")
    monkeypatch.setattr(jobs_router_module.services, "apply_for_job", fail)
    response = client.post(f"/api/v1/worker/requests/{uuid.uuid4()}/apply")
    assert response.status_code == 400
    assert "already applied" in response.json()["detail"]
