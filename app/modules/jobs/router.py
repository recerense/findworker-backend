
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.auth.dependencies import get_current_auth
from app.modules.auth.models import Account, AccountType
from app.modules.jobs import services
from app.modules.jobs.schemas import (
    JobApplicationResponse,
    JobOfferResponse,
    JobRequestDetailResponse,
    JobRequestListResponse,
)
from app.modules.worker.models import WorkerProfile


router = APIRouter(
    prefix="/worker/requests",
    tags=["Worker Job Requests"],
)


def get_current_worker_account(
    current_auth=Depends(get_current_auth),
) -> Account:
    account, _ = current_auth

    if account.account_type != AccountType.WORKER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only worker accounts can access this endpoint.",
        )

    return account


def get_current_worker_profile(
    db: Session = Depends(get_db),
    account: Account = Depends(get_current_worker_account),
) -> WorkerProfile:
    worker = db.query(WorkerProfile).filter(
        WorkerProfile.account_id == account.id,
        WorkerProfile.is_active.is_(True),
    ).first()

    if not worker:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Worker profile not found or inactive.",
        )

    return worker


@router.get(
    "",
    response_model=JobRequestListResponse,
)
def list_nearby_job_requests(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    radius_km: float = Query(25, gt=0, le=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    worker: WorkerProfile = Depends(get_current_worker_profile),
):
    try:
        return services.get_nearby_job_requests(
            db=db,
            worker=worker,
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
            page=page,
            page_size=page_size,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )


@router.get(
    "/{request_id}",
    response_model=JobRequestDetailResponse,
)
def get_job_request_details(
    request_id: UUID,
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    radius_km: float = Query(25, gt=0, le=100),
    db: Session = Depends(get_db),
    worker: WorkerProfile = Depends(get_current_worker_profile),
):
    try:
        result = services.get_job_request_details(
            db=db,
            worker=worker,
            request_id=request_id,
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
        )

        if not result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Job request not found or unavailable.",
            )

        return result

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )


@router.post(
    "/{request_id}/apply",
    response_model=JobApplicationResponse,
    status_code=status.HTTP_201_CREATED,
)
def apply_for_job(
    request_id: UUID,
    db: Session = Depends(get_db),
    worker: WorkerProfile = Depends(get_current_worker_profile),
):
    try:
        return services.apply_for_job(
            db=db,
            worker=worker,
            request_id=request_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )


@router.post(
    "/{request_id}/accept",
    response_model=JobOfferResponse,
)
def accept_job_offer(
    request_id: UUID,
    db: Session = Depends(get_db),
    worker: WorkerProfile = Depends(get_current_worker_profile),
):
    try:
        application, job = services.respond_to_job_offer(
            db=db,
            worker=worker,
            request_id=request_id,
            accept=True,
        )

        return {
            "message": "Job offer accepted successfully.",
            "application": application,
            "job_status": job.status,
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )


@router.post(
    "/{request_id}/reject",
    response_model=JobOfferResponse,
)
def reject_job_offer(
    request_id: UUID,
    db: Session = Depends(get_db),
    worker: WorkerProfile = Depends(get_current_worker_profile),
):
    try:
        application, job = services.respond_to_job_offer(
            db=db,
            worker=worker,
            request_id=request_id,
            accept=False,
        )

        return {
            "message": "Job offer rejected successfully.",
            "application": application,
            "job_status": job.status,
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
