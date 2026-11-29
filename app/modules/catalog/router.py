from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.catalog.schemas import ServiceCategoryResponse
from app.modules.catalog.services import get_active_categories


router = APIRouter(prefix="/catalog", tags=["Catalog"])


@router.get(
    "/categories",
    response_model=list[ServiceCategoryResponse],
)
def list_categories(db: Session = Depends(get_db)):
    return get_active_categories(db)