
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.jobs.models import (
    JobApplicationStatus,
    JobRequestStatus,
)


class JobRequestListItem(BaseModel):
    id: UUID
    title: str
    description: str
    category_name: str
    approximate_location: str
    distance_km: float
    status: JobRequestStatus
    created_at: datetime


class JobRequestListResponse(BaseModel):
    items: list[JobRequestListItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class JobRequestDetailResponse(BaseModel):
    id: UUID
    title: str
    description: str
    category_name: str
    approximate_location: str
    distance_km: float
    status: JobRequestStatus
    created_at: datetime


class JobApplicationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_request_id: UUID
    worker_id: UUID
    status: JobApplicationStatus
    created_at: datetime
    responded_at: datetime | None


class JobOfferResponse(BaseModel):
    message: str
    application: JobApplicationResponse
    job_status: JobRequestStatus
