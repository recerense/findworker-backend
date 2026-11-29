import enum
import uuid
from datetime import datetime
from sqlalchemy import DateTime

from sqlalchemy import (
    Boolean,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    JSON,
    CheckConstraint,
    Index,
    UniqueConstraint, text
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.modules.catalog.models import worker_service_categories


class WorkerVerificationStatus(str, enum.Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class WorkerProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "worker_profiles"

    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )

    full_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    bio: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    experience_years: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
    )

    profile_photo_url: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default="true",
        nullable=False,
    )

    verification_status: Mapped[WorkerVerificationStatus] = mapped_column(
        Enum(
            WorkerVerificationStatus,
            name="worker_verification_status",
            native_enum=True,
        ),
        default=WorkerVerificationStatus.PENDING,
        server_default="PENDING",
        nullable=False,
    )

    categories = relationship(
        "ServiceCategory",
        secondary=worker_service_categories,
        lazy="selectin",
    )

    availability = relationship(
        "WorkerAvailability",
        back_populates="worker",
        uselist=False,
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    pricing = relationship(
        "WorkerPricing",
        back_populates="worker",
        uselist=False,
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    skills = relationship(
    "WorkerSkill",
    back_populates="worker",
    cascade="all, delete-orphan",
    lazy="selectin",
    )


class WorkerSkill(Base):
    __tablename__ = "worker_skills"

    worker_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("worker_profiles.id", ondelete="CASCADE"),
        primary_key=True,
    )

    skill_name: Mapped[str] = mapped_column(
        String(100),
        primary_key=True,
    )

    worker: Mapped["WorkerProfile"] = relationship(
    back_populates="skills"
    )

class WorkerAvailability(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "worker_availability"

    worker_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("worker_profiles.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )

    is_available: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default="true",
        nullable=False,
    )

    weekly_schedule: Mapped[list] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        server_default="[]",
    )

    worker: Mapped["WorkerProfile"] = relationship(
        back_populates="availability",
    )


class WorkerPricing(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "worker_pricing"

    worker_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("worker_profiles.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )

    pricing_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    amount: Mapped[float] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        default="INR",
        server_default="INR",
        nullable=False,
    )

    notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    worker: Mapped["WorkerProfile"] = relationship(
        back_populates="pricing",
    )

