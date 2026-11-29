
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
