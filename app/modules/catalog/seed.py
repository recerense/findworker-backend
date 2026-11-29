from sqlalchemy import select

from app.db.session import SessionLocal
from app.modules.catalog.models import ServiceCategory


INITIAL_CATEGORIES = [
    {"name": "Electrical", "slug": "electrical"},
    {"name": "Plumbing", "slug": "plumbing"},
    {"name": "Carpentry", "slug": "carpentry"},
    {"name": "Painting", "slug": "painting"},
    {"name": "Cleaning", "slug": "cleaning"},
    {"name": "Appliance Repair", "slug": "appliance-repair"},
    {"name": "AC & Refrigeration", "slug": "ac-refrigeration"},
    {"name": "Gardening", "slug": "gardening"},
    {"name": "Masonry", "slug": "masonry"},
    {"name": "Moving", "slug": "moving"},
]


def seed_service_categories():
    db = SessionLocal()

    try:
        for category in INITIAL_CATEGORIES:
            existing = db.scalar(
                select(ServiceCategory).where(
                    ServiceCategory.slug == category["slug"]
                )
            )

            if existing:
                continue

            db.add(ServiceCategory(**category))

        db.commit()
        print("Service categories seeded successfully.")

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


if __name__ == "__main__":
    seed_service_categories()