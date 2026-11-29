import uuid

import pytest
from sqlalchemy import select

from app.modules.catalog.models import ServiceCategory
from app.modules.jobs import services
from app.modules.jobs.models import (
    JobApplication,
    JobApplicationStatus,
    JobRequest,
    JobRequestStatus,
)
from app.modules.worker.models import WorkerProfile


@pytest.fixture
def jobs_context(db_session, worker_account, customer_account):
    category = ServiceCategory(name="Jobs Electrical", slug=f"jobs-electrical-{uuid.uuid4()}")
    db_session.add(category)
    db_session.flush()

    worker = WorkerProfile(
        account_id=worker_account.id,
        full_name="Jobs Worker",
        experience_years=4,
    )
    worker.categories = [category]

    job = JobRequest(
        customer_account_id=customer_account.id,
        category_id=category.id,
        title="Repair wiring",
        description="Repair a faulty switch",
        location_address="Private address 1",
        location_area="Central area",
        latitude=10.0,
        longitude=76.0,
        status=JobRequestStatus.OPEN,
    )
    db_session.add_all([worker, job])
    db_session.flush()
    return category, worker, job


def test_calculate_distance_expression_returns_zero_for_same_coordinates(db_session, jobs_context):
    expression = services.calculate_distance_expression(10.0, 76.0)
    from sqlalchemy import select
    distance = db_session.scalar(select(expression))
    assert abs(float(distance)) < 0.001


def test_get_worker_category_ids(jobs_context):
    category, worker, _ = jobs_context
    assert services.get_worker_category_ids(worker) == [category.id]


def test_get_nearby_job_requests_returns_matching_open_jobs(db_session, jobs_context):
    _, worker, job = jobs_context
    result = services.get_nearby_job_requests(db_session, worker, 10.0, 76.0)
    assert result["total"] == 1
    assert result["items"][0]["id"] == job.id
    assert result["items"][0]["approximate_location"] == "Central area"
    assert "location_address" not in result["items"][0]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"latitude": 91, "longitude": 76},
        {"latitude": 10, "longitude": 181},
        {"latitude": 10, "longitude": 76, "radius_km": 0},
        {"latitude": 10, "longitude": 76, "page": 0},
        {"latitude": 10, "longitude": 76, "page_size": 101},
    ],
)
def test_get_nearby_job_requests_rejects_invalid_parameters(db_session, jobs_context, kwargs):
    _, worker, _ = jobs_context
    params = {"latitude": 10, "longitude": 76}
    params.update(kwargs)
    with pytest.raises(ValueError):
        services.get_nearby_job_requests(db_session, worker, **params)


def test_get_nearby_job_requests_returns_empty_for_worker_without_categories(db_session, jobs_context):
    _, worker, _ = jobs_context
    worker.categories = []
    db_session.flush()
    result = services.get_nearby_job_requests(db_session, worker, 10, 76)
    assert result["items"] == []
    assert result["total"] == 0


def test_get_job_request_details_returns_privacy_safe_details(db_session, jobs_context):
    _, worker, job = jobs_context
    result = services.get_job_request_details(db_session, worker, job.id, 10, 76)
    assert result["id"] == job.id
    assert result["category_name"] == "Jobs Electrical"
    assert "location_address" not in result


def test_get_job_request_details_returns_none_outside_radius(db_session, jobs_context):
    _, worker, job = jobs_context
    result = services.get_job_request_details(
        db_session, worker, job.id, 20.0, 76.0, radius_km=1
    )
    assert result is None


def test_apply_for_job_creates_pending_application(db_session, jobs_context):
    _, worker, job = jobs_context
    application = services.apply_for_job(db_session, worker, job.id)
    assert application.status == JobApplicationStatus.PENDING
    assert application.worker_id == worker.id


def test_apply_for_job_rejects_duplicate(db_session, jobs_context):
    _, worker, job = jobs_context
    services.apply_for_job(db_session, worker, job.id)
    with pytest.raises(ValueError, match="already applied"):
        services.apply_for_job(db_session, worker, job.id)


def test_apply_for_job_rejects_closed_job(db_session, jobs_context):
    _, worker, job = jobs_context
    job.status = JobRequestStatus.CANCELLED
    db_session.flush()
    with pytest.raises(ValueError, match="not available"):
        services.apply_for_job(db_session, worker, job.id)


def test_respond_to_job_offer_accepts_selected_offer(db_session, jobs_context):
    _, worker, job = jobs_context
    application = JobApplication(
        job_request_id=job.id,
        worker_id=worker.id,
        status=JobApplicationStatus.SELECTED,
    )
    db_session.add(application)
    db_session.flush()

    updated_application, updated_job = services.respond_to_job_offer(
        db_session, worker, job.id, accept=True
    )
    assert updated_application.status == JobApplicationStatus.ACCEPTED
    assert updated_application.responded_at is not None
    assert updated_job.status == JobRequestStatus.ASSIGNED


def test_respond_to_job_offer_rejects_selected_offer(db_session, jobs_context):
    _, worker, job = jobs_context
    application = JobApplication(
        job_request_id=job.id,
        worker_id=worker.id,
        status=JobApplicationStatus.SELECTED,
    )
    db_session.add(application)
    db_session.flush()

    updated_application, updated_job = services.respond_to_job_offer(
        db_session, worker, job.id, accept=False
    )
    assert updated_application.status == JobApplicationStatus.REJECTED
    assert updated_job.status == JobRequestStatus.OPEN


def test_respond_to_job_offer_rejects_unselected_application(db_session, jobs_context):
    _, worker, job = jobs_context
    db_session.add(JobApplication(
        job_request_id=job.id,
        worker_id=worker.id,
        status=JobApplicationStatus.PENDING,
    ))
    db_session.flush()
    with pytest.raises(ValueError, match="has not been selected"):
        services.respond_to_job_offer(db_session, worker, job.id, accept=True)


def test_respond_to_job_offer_rejects_missing_job(db_session, jobs_context):
    _, worker, _ = jobs_context
    with pytest.raises(ValueError, match="not found"):
        services.respond_to_job_offer(db_session, worker, uuid.uuid4(), accept=True)
