
from datetime import time
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

class WorkerProfileCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    bio: str | None = None
    experience_years: int = Field(default=0, ge=0, le=60)
    profile_photo_url: str | None = Field(default=None, max_length=500)


class WorkerProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    bio: str | None = None
    experience_years: int | None = Field(default=None, ge=0, le=60)
    profile_photo_url: str | None = Field(default=None, max_length=500)


class WorkerProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    account_id: UUID
    full_name: str
    bio: str | None
    experience_years: int
    profile_photo_url: str | None
    verification_status: str
    is_active: bool


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------

class WorkerCategorySelectionUpdate(BaseModel):
    category_ids: list[UUID] = Field(max_length=20)


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------

class WorkerSkillsUpdate(BaseModel):
    skills: list[str] = Field(max_length=30)

    @field_validator("skills")
    @classmethod
    def validate_skills(cls, values: list[str]) -> list[str]:
        cleaned = [
            skill.strip()
            for skill in values
            if skill.strip()
        ]

        if any(len(skill) > 100 for skill in cleaned):
            raise ValueError("Each skill must be 100 characters or fewer.")

        unique = []
        seen = set()

        for skill in cleaned:
            normalized = skill.casefold()

            if normalized not in seen:
                seen.add(normalized)
                unique.append(skill)

        return unique


class WorkerSkillsResponse(BaseModel):
    skills: list[str]


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------

Weekday = Literal[
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]


class DailyAvailability(BaseModel):
    day: Weekday
    is_working: bool = True
    start_time: time | None = None
    end_time: time | None = None

    @model_validator(mode="after")
    def validate_schedule(self):
        if self.is_working:
            if self.start_time is None or self.end_time is None:
                raise ValueError(
                    f"Working hours are required for {self.day}."
                )

            if self.end_time <= self.start_time:
                raise ValueError(
                    "End time must be later than start time."
                )

        else:
            if self.start_time is not None or self.end_time is not None:
                raise ValueError(
                    f"Non-working day {self.day} cannot have working hours."
                )

        return self


class WorkerAvailabilityUpdate(BaseModel):
    is_available: bool = True
    weekly_schedule: list[DailyAvailability] = Field(max_length=7)

    @field_validator("weekly_schedule")
    @classmethod
    def validate_schedule(cls, schedule):
        days = [item.day for item in schedule]

        if len(days) != len(set(days)):
            raise ValueError("Each weekday can only be included once.")

        return schedule


class WorkerAvailabilityStatusUpdate(BaseModel):
    is_available: bool


class WorkerAvailabilityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    is_available: bool
    weekly_schedule: list[DailyAvailability]


# ---------------------------------------------------------------------------
# Pricing
# ---------------------------------------------------------------------------

PricingType = Literal["hourly", "daily", "fixed"]


class WorkerPricingUpdate(BaseModel):
    pricing_type: PricingType
    amount: float = Field(gt=0, le=10_000_000)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("currency", mode="before")
    @classmethod
    def normalize_currency(cls, value):
        if isinstance(value, str):
            return value.strip().upper()
        return value


class WorkerPricingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    pricing_type: str
    amount: float
    currency: str
    notes: str | None
