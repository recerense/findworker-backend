
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.catalog.models import ServiceCategory
from app.modules.worker.models import (
    WorkerProfile,
    WorkerSkill,
    WorkerAvailability,
    WorkerPricing,
)


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

def deactivate_worker_profile(
    db: Session,
    worker: WorkerProfile,
) -> WorkerProfile:
    try:
        worker.is_active = False

        db.commit()
        db.refresh(worker)

        return worker
    except Exception:
        db.rollback()
        raise


def update_worker_profile(
    db: Session,
    worker: WorkerProfile,
    update_data: dict,
) -> WorkerProfile:
    try:
        for field, value in update_data.items():
            setattr(worker, field, value)

        db.commit()
        db.refresh(worker)

        return worker
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------

def update_worker_categories(
    db: Session,
    worker: WorkerProfile,
    category_ids: list[UUID],
) -> WorkerProfile:
    unique_category_ids = set(category_ids)

    categories = list(
        db.scalars(
            select(ServiceCategory).where(
                ServiceCategory.id.in_(unique_category_ids),
                ServiceCategory.is_active.is_(True),
            )
        ).all()
    )

    if len(categories) != len(unique_category_ids):
        raise ValueError("One or more category IDs are invalid or inactive.")

    try:
        worker.categories = categories

        db.commit()
        db.refresh(worker)

        return worker
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------

def get_worker_skills(
    db: Session,
    worker: WorkerProfile,
) -> list[str]:
    return [
        skill.skill_name
        for skill in db.scalars(
            select(WorkerSkill).where(
                WorkerSkill.worker_id == worker.id
            )
        ).all()
    ]


def update_worker_skills(
    db: Session,
    worker: WorkerProfile,
    skills: list[str],
) -> list[str]:
    cleaned_skills = []
    seen = set()

    for skill in skills:
        skill = skill.strip()

        if not skill:
            continue

        normalized = skill.casefold()

        if normalized not in seen:
            seen.add(normalized)
            cleaned_skills.append(skill)

    try:
        db.query(WorkerSkill).filter(
            WorkerSkill.worker_id == worker.id
        ).delete(synchronize_session=False)

        db.add_all(
            [
                WorkerSkill(
                    worker_id=worker.id,
                    skill_name=skill,
                )
                for skill in cleaned_skills
            ]
        )

        db.commit()

        return cleaned_skills
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------

def get_worker_availability(
    db: Session,
    worker: WorkerProfile,
) -> WorkerAvailability | None:
    return db.scalar(
        select(WorkerAvailability).where(
            WorkerAvailability.worker_id == worker.id
        )
    )


def update_worker_availability(
    db: Session,
    worker: WorkerProfile,
    is_available: bool,
    weekly_schedule: list[dict],
) -> WorkerAvailability:
    try:
        availability = get_worker_availability(db, worker)

        if availability is None:
            availability = WorkerAvailability(
                worker_id=worker.id,
                is_available=is_available,
                weekly_schedule=weekly_schedule,
            )
            db.add(availability)
        else:
            availability.is_available = is_available
            availability.weekly_schedule = weekly_schedule

        db.commit()
        db.refresh(availability)

        return availability
    except Exception:
        db.rollback()
        raise


def update_worker_availability_status(
    db: Session,
    worker: WorkerProfile,
    is_available: bool,
) -> WorkerAvailability:
    try:
        availability = get_worker_availability(db, worker)

        if availability is None:
            availability = WorkerAvailability(
                worker_id=worker.id,
                is_available=is_available,
                weekly_schedule=[],
            )
            db.add(availability)
        else:
            availability.is_available = is_available

        db.commit()
        db.refresh(availability)

        return availability
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# Pricing
# ---------------------------------------------------------------------------

def get_worker_pricing(
    db: Session,
    worker: WorkerProfile,
) -> WorkerPricing | None:
    return db.scalar(
        select(WorkerPricing).where(
            WorkerPricing.worker_id == worker.id
        )
    )


def update_worker_pricing(
    db: Session,
    worker: WorkerProfile,
    pricing_type: str,
    amount: float,
    currency: str,
    notes: str | None,
) -> WorkerPricing:
    try:
        pricing = get_worker_pricing(db, worker)

        if pricing is None:
            pricing = WorkerPricing(
                worker_id=worker.id,
                pricing_type=pricing_type,
                amount=amount,
                currency=currency,
                notes=notes,
            )
            db.add(pricing)
        else:
            pricing.pricing_type = pricing_type
            pricing.amount = amount
            pricing.currency = currency
            pricing.notes = notes

        db.commit()
        db.refresh(pricing)

        return pricing
    except Exception:
        db.rollback()
        raise

import math
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import Float, cast, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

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
        .join(
            JobRequest.category,
        )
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
