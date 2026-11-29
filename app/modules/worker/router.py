from fastapi import APIRouter, Depends, HTTPException, status, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.auth.dependencies import get_current_auth
from app.modules.auth.models import AccountType
from app.modules.catalog.schemas import ServiceCategoryResponse
from app.modules.worker.models import WorkerProfile
from app.modules.worker.schemas import (
    WorkerProfileCreate,
    WorkerProfileResponse,
    WorkerProfileUpdate,
    WorkerCategorySelectionUpdate,
    WorkerSkillsUpdate,
    WorkerSkillsResponse,
    WorkerAvailabilityUpdate,
    WorkerAvailabilityStatusUpdate,
    WorkerAvailabilityResponse,
    WorkerPricingUpdate,
    WorkerPricingResponse,
)
from app.modules.worker.services import (
    update_worker_categories,
    deactivate_worker_profile,
    update_worker_profile,
    get_worker_skills,
    update_worker_skills,
    get_worker_availability,
    update_worker_availability,
    update_worker_availability_status,
    get_worker_pricing,
    update_worker_pricing,
)

router = APIRouter(prefix="/worker", tags=["Worker"])


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------

def get_current_worker_account(
    current_auth=Depends(get_current_auth),
):
    account, _ = current_auth

    if account.account_type != AccountType.WORKER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Worker account required",
        )

    return account


def get_current_worker(
    account=Depends(get_current_worker_account),
    db: Session = Depends(get_db),
):
    profile = db.scalar(
        select(WorkerProfile).where(
            WorkerProfile.account_id == account.id
        )
    )

    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Worker profile not found",
        )

    if not profile.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Worker profile is inactive",
        )

    return account


def get_worker_profile_or_404(
    db: Session,
    account_id,
) -> WorkerProfile:
    profile = db.scalar(
        select(WorkerProfile).where(
            WorkerProfile.account_id == account_id
        )
    )

    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Worker profile not found",
        )

    if not profile.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Worker profile is inactive",
        )

    return profile


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

@router.post(
    "/profile",
    response_model=WorkerProfileResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_worker_profile(
    payload: WorkerProfileCreate,
    db: Session = Depends(get_db),
    worker=Depends(get_current_worker_account),
):
    existing_profile = db.scalar(
        select(WorkerProfile).where(
            WorkerProfile.account_id == worker.id
        )
    )

    if existing_profile is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Worker profile already exists",
        )

    profile = WorkerProfile(
        account_id=worker.id,
        full_name=payload.full_name,
        bio=payload.bio,
        experience_years=payload.experience_years,
        profile_photo_url=payload.profile_photo_url,
    )

    db.add(profile)
    db.commit()
    db.refresh(profile)

    return profile


@router.get(
    '/profile',
    response_model=WorkerProfileResponse,
)
def get_worker_profile(
    db: Session = Depends(get_db),
    worker=Depends(get_current_worker),
):
    return get_worker_profile_or_404(db, worker.id)


@router.put(
    '/profile',
    response_model=WorkerProfileResponse,
)
def edit_worker_profile(
    payload: WorkerProfileUpdate,
    db: Session = Depends(get_db),
    worker=Depends(get_current_worker),
):
    profile = get_worker_profile_or_404(db, worker.id)

    update_data = payload.model_dump(
        exclude_unset=True,
        exclude_none=True,
    )

    if not update_data:
        return profile

    return update_worker_profile(
        db,
        profile,
        update_data,
    )


@router.delete(
    '/profile',
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_worker_profile(
    db: Session = Depends(get_db),
    worker=Depends(get_current_worker),
):
    profile = get_worker_profile_or_404(db, worker.id)

    deactivate_worker_profile(db, profile)

    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------

@router.get(
    '/categories',
    response_model=list[ServiceCategoryResponse],
)
def get_worker_categories(
    db: Session = Depends(get_db),
    worker=Depends(get_current_worker),
):
    profile = get_worker_profile_or_404(db, worker.id)

    return profile.categories


@router.put(
    '/categories',
    response_model=list[ServiceCategoryResponse],
)
def set_worker_categories(
    payload: WorkerCategorySelectionUpdate,
    db: Session = Depends(get_db),
    worker=Depends(get_current_worker),
):
    profile = get_worker_profile_or_404(db, worker.id)

    try:
        updated_profile = update_worker_categories(
            db,
            profile,
            payload.category_ids,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    return updated_profile.categories


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------

@router.get(
    '/skills',
    response_model=WorkerSkillsResponse,
)
def get_skills(
    db: Session = Depends(get_db),
    worker=Depends(get_current_worker),
):
    profile = get_worker_profile_or_404(db, worker.id)

    return {
        "skills": get_worker_skills(db, profile),
    }


@router.put(
    '/skills',
    response_model=WorkerSkillsResponse,
)
def set_skills(
    payload: WorkerSkillsUpdate,
    db: Session = Depends(get_db),
    worker=Depends(get_current_worker),
):
    profile = get_worker_profile_or_404(db, worker.id)

    skills = update_worker_skills(
        db,
        profile,
        payload.skills,
    )

    return {"skills": skills}


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------

@router.get(
    '/availability',
    response_model=WorkerAvailabilityResponse,
)
def get_availability(
    db: Session = Depends(get_db),
    worker=Depends(get_current_worker),
):
    profile = get_worker_profile_or_404(db, worker.id)

    availability = get_worker_availability(db, profile)

    if availability is None:
        return {
            "is_available": True,
            "weekly_schedule": [],
        }

    return availability


@router.put(
    '/availability',
    response_model=WorkerAvailabilityResponse,
)
def set_availability(
    payload: WorkerAvailabilityUpdate,
    db: Session = Depends(get_db),
    worker=Depends(get_current_worker),
):
    profile = get_worker_profile_or_404(db, worker.id)

    weekly_schedule = [
        item.model_dump(mode="json")
        for item in payload.weekly_schedule
    ]

    return update_worker_availability(
        db,
        profile,
        payload.is_available,
        weekly_schedule,
    )


@router.patch(
    '/availability/status',
    response_model=WorkerAvailabilityResponse,
)
def set_availability_status(
    payload: WorkerAvailabilityStatusUpdate,
    db: Session = Depends(get_db),
    worker=Depends(get_current_worker),
):
    profile = get_worker_profile_or_404(db, worker.id)

    return update_worker_availability_status(
        db,
        profile,
        payload.is_available,
    )


# ---------------------------------------------------------------------------
# Pricing
# ---------------------------------------------------------------------------

@router.get(
    '/pricing',
    response_model=WorkerPricingResponse,
)
def get_pricing(
    db: Session = Depends(get_db),
    worker=Depends(get_current_worker),
):
    profile = get_worker_profile_or_404(db, worker.id)

    pricing = get_worker_pricing(db, profile)

    if pricing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Worker pricing not found",
        )

    return pricing


@router.put(
    '/pricing',
    response_model=WorkerPricingResponse,
)
def set_pricing(
    payload: WorkerPricingUpdate,
    db: Session = Depends(get_db),
    worker=Depends(get_current_worker),
):
    profile = get_worker_profile_or_404(db, worker.id)

    return update_worker_pricing(
        db,
        profile,
        payload.pricing_type,
        payload.amount,
        payload.currency,
        payload.notes,
    )