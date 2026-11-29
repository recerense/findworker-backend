import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    String,
    Text,
    CheckConstraint,
    Index,
    UniqueConstraint,
    text,
    Numeric
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class JobRequestStatus(str, enum.Enum):
    OPEN = "OPEN"
    ASSIGNED = "ASSIGNED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class JobApplicationStatus(str, enum.Enum):
    PENDING = "PENDING"
    SELECTED = "SELECTED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    WITHDRAWN = "WITHDRAWN"


class JobRequest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "job_requests"

    __table_args__ = (
        CheckConstraint(
            "latitude >= -90 AND latitude <= 90",
            name="ck_job_requests_latitude",
        ),
        CheckConstraint(
            "longitude >= -180 AND longitude <= 180",
            name="ck_job_requests_longitude",
        ),

        Index("ix_job_requests_status_category", "status", "category_id"),
    )

    customer_account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )

    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("service_categories.id"),
        nullable=False,
    )

    title: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    location_address: Mapped[str] = mapped_column(
        String(500), nullable=False
    )

    location_area: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    latitude: Mapped[float] = mapped_column(Numeric(9, 6), nullable=False)
    longitude: Mapped[float] = mapped_column(Numeric(9, 6), nullable=False)

    status: Mapped[JobRequestStatus] = mapped_column(
        Enum(JobRequestStatus, name="job_request_status"),
        default=JobRequestStatus.OPEN,
        server_default="OPEN",
        nullable=False,
    )

    customer = relationship("Account")
    category = relationship("ServiceCategory")
    applications = relationship(
        "JobApplication",
        back_populates="job_request",
        cascade="all, delete-orphan",
    )


class JobApplication(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "job_applications"

    __table_args__ = (
        UniqueConstraint(
            "job_request_id",
            "worker_id",
            name="uq_job_application_request_worker",
        ),

        Index(
            "uq_job_applications_one_accepted_per_request",
            "job_request_id",
            unique=True,
            postgresql_where=text("status = 'ACCEPTED'"),
        ),

        Index("ix_job_applications_worker_status", "worker_id", "status"),
    )

    job_request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("job_requests.id", ondelete="CASCADE"),
        nullable=False,
    )

    worker_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("worker_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )

    status: Mapped[JobApplicationStatus] = mapped_column(
        Enum(JobApplicationStatus, name="job_application_status"),
        default=JobApplicationStatus.PENDING,
        server_default="PENDING",
        nullable=False,
    )

    job_request = relationship(
        "JobRequest",
        back_populates="applications",
    )

    worker = relationship("WorkerProfile")

    responded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )   
