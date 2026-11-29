from fastapi.testclient import TestClient
import uuid

from app.db.session import get_db
from app.main import app
from app.modules.catalog.models import ServiceCategory


def test_list_categories_returns_active_categories(db_session):
    suffix = uuid.uuid4().hex[:8]

    active = ServiceCategory(
        name=f"Electrical-{suffix}",
        slug=f"electrical-{suffix}",
    )

    inactive = ServiceCategory(
        name=f"Hidden-{suffix}",
        slug=f"hidden-{suffix}",
        is_active=False,
    )

    db_session.add_all([active, inactive])
    db_session.flush()

    app.dependency_overrides[get_db] = lambda: db_session
    try:
        response = TestClient(app).get("/api/v1/catalog/categories")
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 200
    categories = response.json()
    category_names = {category["name"] for category in categories}

    assert active.name in category_names
    assert inactive.name not in category_names
    assert [category["name"] for category in categories] == sorted(category_names)
