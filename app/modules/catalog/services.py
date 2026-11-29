from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.catalog.models import ServiceCategory


def get_active_categories(db: Session) -> list[ServiceCategory]:
    statement = (
        select(ServiceCategory)
        .where(ServiceCategory.is_active.is_(True))
        .order_by(ServiceCategory.name.asc())
    )

    return list(db.scalars(statement).all())