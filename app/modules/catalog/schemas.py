from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ServiceCategoryResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    description: str | None
    icon: str | None

    model_config = ConfigDict(from_attributes=True)