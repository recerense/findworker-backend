from types import SimpleNamespace
from unittest.mock import MagicMock
import uuid

import pytest

from app.modules.catalog import services, seed
from app.modules.catalog.models import ServiceCategory


def test_get_active_categories_returns_active_categories_in_name_order(db_session):
    suffix = uuid.uuid4().hex[:8]

    active_b = ServiceCategory(
        name=f"Plumbing-{suffix}",
        slug=f"plumbing-{suffix}",
    )

    active_a = ServiceCategory(
        name=f"Electrical-{suffix}",
        slug=f"electrical-{suffix}",
    )

    inactive = ServiceCategory(
        name=f"Inactive-{suffix}",
        slug=f"inactive-{suffix}",
        is_active=False,
    )

    db_session.add_all([active_b, inactive, active_a])
    db_session.flush()

    result = services.get_active_categories(db_session)

    result_names = [category.name for category in result]

    assert active_a.name in result_names
    assert active_b.name in result_names
    assert inactive.name not in result_names
    assert result_names == sorted(result_names)
    assert all(category.is_active for category in result)


def test_seed_service_categories_inserts_missing_and_skips_existing(monkeypatch):
    existing_slugs = {"electrical"}
    added = []

    class FakeQueryResult:
        def __init__(self, value):
            self.value = value

        def scalar_one_or_none(self):
            return self.value

    class FakeSession:
        def scalar(self, statement):
            # The seed query compares ServiceCategory.slug to a literal.
            compiled = str(statement.compile(compile_kwargs={"literal_binds": True}))
            slug = next(
                (item["slug"] for item in seed.INITIAL_CATEGORIES if item["slug"] in compiled),
                None,
            )
            return object() if slug in existing_slugs else None

        def add(self, value):
            added.append(value)

        def commit(self):
            self.committed = True

        def rollback(self):
            self.rolled_back = True

        def close(self):
            self.closed = True

    fake_session = FakeSession()
    monkeypatch.setattr(seed, "SessionLocal", lambda: fake_session)
    monkeypatch.setattr("builtins.print", lambda *args, **kwargs: None)

    seed.seed_service_categories()

    assert len(added) == len(seed.INITIAL_CATEGORIES) - 1
    assert all(isinstance(item, ServiceCategory) for item in added)
    assert fake_session.committed is True
    assert fake_session.closed is True


def test_seed_service_categories_rolls_back_and_closes_on_error(monkeypatch):
    class BrokenSession:
        rolled_back = False
        closed = False

        def scalar(self, statement):
            raise RuntimeError("database unavailable")

        def rollback(self):
            self.rolled_back = True

        def close(self):
            self.closed = True

    fake_session = BrokenSession()
    monkeypatch.setattr(seed, "SessionLocal", lambda: fake_session)

    with pytest.raises(RuntimeError, match="database unavailable"):
        seed.seed_service_categories()

    assert fake_session.rolled_back is True
    assert fake_session.closed is True
