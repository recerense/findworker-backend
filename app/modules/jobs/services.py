
import math
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session, contains_eager
from sqlalchemy import Float, cast, func, select
from sqlalchemy.exc import IntegrityError

from app.modules.jobs.models import (
    JobApplication,
    JobApplicationStatus,
    JobRequest,
    JobRequestStatus,
)
from app.modules.worker.models import WorkerProfile


DEFAULT_RADIUS_KM = 25.0
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
EARTH_RADIUS_KM = 6371.0


def calculate_distance_expression(latitude: float, longitude: float):
    """Return a SQL expression calculating Haversine distance in kilometres."""

    job_lat = func.radians(cast(JobRequest.latitude, Float))
    job_lon = func.radians(cast(JobRequest.longitude, Float))

    worker_lat = math.radians(latitude)
    worker_lon = math.radians(longitude)

    delta_lat = job_lat - worker_lat
    delta_lon = job_lon - worker_lon

    a = (
        func.pow(func.sin(delta_lat / 2), 2)
        + func.cos(worker_lat)
        * func.cos(job_lat)
        * func.pow(func.sin(delta_lon / 2), 2)
    )

    # Protect against floating-point rounding outside the valid range.
    a = func.least(1.0, func.greatest(0.0, a))

    return (
        2
        * EARTH_RADIUS_KM
        * func.atan2(func.sqrt(a), func.sqrt(1.0 - a))
    )


def get_worker_category_ids(worker: WorkerProfile) -> list[UUID]:
    """Get the service category IDs selected by a worker."""

    return [category.id for category in worker.categories]


def get_nearby_job_requests(
    db: Session,
    worker: WorkerProfile,
    latitude: float,
    longitude: float,
    radius_km: float = DEFAULT_RADIUS_KM,
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
) -> dict:
    """Return open jobs matching the worker's categories and location."""

    if not -90 <= latitude <= 90:
        raise ValueError("Latitude must be between -90 and 90.")

    if not -180 <= longitude <= 180:
        raise ValueError("Longitude must be between -180 and 180.")

    if radius_km <= 0:
        raise ValueError("Radius must be greater than zero.")

    if page < 1:
        raise ValueError("Page must be at least 1.")

    if not 1 <= page_size <= MAX_PAGE_SIZE:
        raise ValueError(
            f"Page size must be between 1 and {MAX_PAGE_SIZE}."
        )

    category_ids = get_worker_category_ids(worker)

    if not category_ids:
        return {
            "items": [],
            "total": 0,
            "page": page,
            "page_size": page_size,
            "total_pages": 0,
        }

    distance = calculate_distance_expression(latitude, longitude)

    filters = [
        JobRequest.status == JobRequestStatus.OPEN,
        JobRequest.category_id.in_(category_ids),
        distance <= radius_km,
    ]

    total = db.scalar(
        select(func.count(JobRequest.id)).where(*filters)
    ) or 0

    total_pages = math.ceil(total / page_size) if total else 0

    statement = (
        select(JobRequest, distance.label("distance_km"))
        .join(JobRequest.category)
        .options(contains_eager(JobRequest.category))
        .where(*filters)
        .order_by(distance.asc(), JobRequest.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    results = db.execute(statement).all()

    items = [
        {
            "id": job.id,
            "title": job.title,
            "description": job.description,
            "category_name": job.category.name,
            "approximate_location": job.location_area,
            "distance_km": round(float(distance_km), 2),
            "status": job.status,
            "created_at": job.created_at,
        }
        for job, distance_km in results
    ]

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


def get_job_request_details(
    db: Session,
    worker: WorkerProfile,
    request_id: UUID,
    latitude: float,
    longitude: float,
    radius_km: float = DEFAULT_RADIUS_KM,
) -> dict | None:
    """Return privacy-safe details for a nearby open job."""

    if not -90 <= latitude <= 90:
        raise ValueError("Latitude must be between -90 and 90.")

    if not -180 <= longitude <= 180:
        raise ValueError("Longitude must be between -180 and 180.")

    if radius_km <= 0:
        raise ValueError("Radius must be greater than zero.")

    category_ids = get_worker_category_ids(worker)

    if not category_ids:
        return None

    distance = calculate_distance_expression(latitude, longitude)

    statement = (
    select(JobRequest, distance.label("distance_km"))
    .join(JobRequest.category)
    .options(contains_eager(JobRequest.category))
    .where(
        JobRequest.id == request_id,
        JobRequest.status == JobRequestStatus.OPEN,
        JobRequest.category_id.in_(category_ids),
        distance <= radius_km,
    )
    )

    result = db.execute(statement).first()

    if not result:
        return None

    job, distance_km = result

    return {
        "id": job.id,
        "title": job.title,
        "description": job.description,
        "category_name": job.category.name,
        "approximate_location": job.location_area,
        "distance_km": round(float(distance_km), 2),
        "status": job.status,
        "created_at": job.created_at,
    }


def apply_for_job(
    db: Session,
    worker: WorkerProfile,
    request_id: UUID,
) -> JobApplication:
    """Create a pending application for an open job."""

    job = db.get(JobRequest, request_id)

    if not job or job.status != JobRequestStatus.OPEN:
        raise ValueError("Job request is not available.")

    category_ids = get_worker_category_ids(worker)

    if job.category_id not in category_ids:
        raise ValueError(
            "You cannot apply for a job outside your selected categories."
        )

    existing_application = db.scalar(
        select(JobApplication).where(
            JobApplication.job_request_id == request_id,
            JobApplication.worker_id == worker.id,
        )
    )

    if existing_application:
        raise ValueError("You have already applied for this job.")

    application = JobApplication(
        job_request_id=request_id,
        worker_id=worker.id,
        status=JobApplicationStatus.PENDING,
    )

    db.add(application)

    try:
        db.commit()
        db.refresh(application)
        return application

    except IntegrityError:
        db.rollback()
        raise ValueError("You have already applied for this job.")


def respond_to_job_offer(
    db: Session,
    worker: WorkerProfile,
    request_id: UUID,
    accept: bool,
) -> tuple[JobApplication, JobRequest]:
    """Accept or reject a customer-selected job offer."""

    # Lock the job row to prevent concurrent acceptances.
    job = db.scalar(
        select(JobRequest)
        .where(JobRequest.id == request_id)
        .with_for_update()
    )

    if not job:
        raise ValueError("Job request not found.")

    if job.status != JobRequestStatus.OPEN:
        raise ValueError("This job is no longer available.")

    # Lock this worker's application as well.
    application = db.scalar(
        select(JobApplication)
        .where(
            JobApplication.job_request_id == request_id,
            JobApplication.worker_id == worker.id,
        )
        .with_for_update()
    )

    if not application:
        raise ValueError("You have not applied for this job.")

    if application.status != JobApplicationStatus.SELECTED:
        raise ValueError("This application has not been selected by the customer.")

    application.responded_at = datetime.now(timezone.utc)

    if accept:
        application.status = JobApplicationStatus.ACCEPTED
        job.status = JobRequestStatus.ASSIGNED
    else:
        application.status = JobApplicationStatus.REJECTED

    try:
        db.commit()
        db.refresh(application)
        db.refresh(job)

        return application, job

    except IntegrityError:
        db.rollback()
        raise ValueError("Unable to process this job offer.")
