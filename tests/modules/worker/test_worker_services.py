import uuid

import pytest
from unittest.mock import Mock

from app.modules.catalog.models import ServiceCategory
from app.modules.worker import services
from app.modules.worker.models import (
    WorkerAvailability,
    WorkerPricing,
    WorkerProfile,
    WorkerSkill,
)


@pytest.fixture
def worker_profile(db_session, worker_account):
    profile = WorkerProfile(
        account_id=worker_account.id,
        full_name="Test Worker",
        experience_years=3,
    )
    db_session.add(profile)
    db_session.flush()
    return profile

def mock_commit_failure(monkeypatch, db_session):
    def fail_commit():
        raise RuntimeError("Database commit failed")

    rollback_mock = Mock()

    monkeypatch.setattr(db_session, "commit", fail_commit)
    monkeypatch.setattr(db_session, "rollback", rollback_mock)

    return rollback_mock


def test_deactivate_worker_profile(db_session, worker_profile):
    result = services.deactivate_worker_profile(db_session, worker_profile)
    assert result.is_active is False


def test_update_worker_profile(db_session, worker_profile):
    result = services.update_worker_profile(
        db_session, worker_profile, {"full_name": "Updated Worker", "experience_years": 5}
    )
    assert result.full_name == "Updated Worker"
    assert result.experience_years == 5


def test_update_worker_categories(db_session, worker_profile):
    suffix = uuid.uuid4().hex[:8]

    category = ServiceCategory(
        name=f"Electrical-{suffix}",
        slug=f"electrical-{suffix}",
    )
    db_session.add(category)
    db_session.flush()

    result = services.update_worker_categories(
        db_session, worker_profile, [category.id, category.id]
    )
    assert [item.id for item in result.categories] == [category.id]


def test_update_worker_categories_rejects_inactive_or_unknown_id(db_session, worker_profile):
    with pytest.raises(ValueError, match="invalid or inactive"):
        services.update_worker_categories(db_session, worker_profile, [uuid.uuid4()])


def test_get_worker_skills(db_session, worker_profile):
    db_session.add_all([
        WorkerSkill(worker_id=worker_profile.id, skill_name="Wiring"),
        WorkerSkill(worker_id=worker_profile.id, skill_name="Repairs"),
    ])
    db_session.flush()

    assert set(services.get_worker_skills(db_session, worker_profile)) == {"Wiring", "Repairs"}


def test_update_worker_skills_normalizes_and_deduplicates(db_session, worker_profile):
    result = services.update_worker_skills(
        db_session, worker_profile, [" Wiring ", "wiring", "", "Repairs"]
    )
    assert result == ["Wiring", "Repairs"]
    assert set(services.get_worker_skills(db_session, worker_profile)) == {"Wiring", "Repairs"}


def test_get_worker_availability_returns_none_when_missing(db_session, worker_profile):
    assert services.get_worker_availability(db_session, worker_profile) is None


def test_update_worker_availability_creates_record(db_session, worker_profile):
    schedule = [{"day": "monday", "is_working": True}]
    result = services.update_worker_availability(
        db_session, worker_profile, True, schedule
    )
    assert result.is_available is True
    assert result.weekly_schedule == schedule


def test_update_worker_availability_updates_existing_record(db_session, worker_profile):
    services.update_worker_availability(db_session, worker_profile, True, [])
    result = services.update_worker_availability(
        db_session, worker_profile, False, [{"day": "tuesday"}]
    )
    assert result.is_available is False
    assert result.weekly_schedule == [{"day": "tuesday"}]


def test_update_worker_availability_status_creates_record(db_session, worker_profile):
    result = services.update_worker_availability_status(
        db_session, worker_profile, False
    )
    assert result.is_available is False
    assert result.weekly_schedule == []


def test_update_worker_availability_status_updates_existing_record(db_session, worker_profile):
    services.update_worker_availability_status(db_session, worker_profile, False)
    result = services.update_worker_availability_status(
        db_session, worker_profile, True
    )
    assert result.is_available is True


def test_get_worker_pricing_returns_none_when_missing(db_session, worker_profile):
    assert services.get_worker_pricing(db_session, worker_profile) is None


def test_update_worker_pricing_creates_record(db_session, worker_profile):
    result = services.update_worker_pricing(
        db_session, worker_profile, "hourly", 250, "INR", "Basic rate"
    )
    assert result.pricing_type == "hourly"
    assert float(result.amount) == 250.0
    assert result.currency == "INR"
    assert result.notes == "Basic rate"


def test_update_worker_pricing_updates_existing_record(db_session, worker_profile):
    services.update_worker_pricing(
        db_session, worker_profile, "hourly", 250, "INR", None
    )
    result = services.update_worker_pricing(
        db_session, worker_profile, "daily", 1500, "USD", "Updated"
    )
    assert result.pricing_type == "daily"
    assert float(result.amount) == 1500.0
    assert result.currency == "USD"
    assert result.notes == "Updated"


def test_deactivate_worker_profile_rolls_back_on_error(
    db_session, worker_profile, monkeypatch
):
    rollback_mock = mock_commit_failure(monkeypatch, db_session)

    with pytest.raises(RuntimeError, match="Database commit failed"):
        services.deactivate_worker_profile(db_session, worker_profile)

    rollback_mock.assert_called_once()


def test_update_worker_profile_rolls_back_on_error(
    db_session, worker_profile, monkeypatch
):
    rollback_mock = mock_commit_failure(monkeypatch, db_session)

    with pytest.raises(RuntimeError, match="Database commit failed"):
        services.update_worker_profile(
            db_session, worker_profile, {"full_name": "Updated"}
        )

    rollback_mock.assert_called_once()


def test_update_worker_categories_rolls_back_on_error(
    db_session, worker_profile, monkeypatch
):
    suffix = uuid.uuid4().hex[:8]

    category = ServiceCategory(
        name=f"Electrical-{suffix}",
        slug=f"electrical-{suffix}",
    )
    db_session.add(category)
    db_session.flush()

    rollback_mock = mock_commit_failure(monkeypatch, db_session)

    with pytest.raises(RuntimeError, match="Database commit failed"):
        services.update_worker_categories(
            db_session, worker_profile, [category.id]
        )

    rollback_mock.assert_called_once()


def test_update_worker_skills_rolls_back_on_error(
    db_session, worker_profile, monkeypatch
):
    rollback_mock = mock_commit_failure(monkeypatch, db_session)

    with pytest.raises(RuntimeError, match="Database commit failed"):
        services.update_worker_skills(
            db_session, worker_profile, ["Wiring", "Repairs"]
        )

    rollback_mock.assert_called_once()


def test_update_worker_availability_rolls_back_on_error(
    db_session, worker_profile, monkeypatch
):
    rollback_mock = mock_commit_failure(monkeypatch, db_session)

    with pytest.raises(RuntimeError, match="Database commit failed"):
        services.update_worker_availability(
            db_session,
            worker_profile,
            True,
            [{"day": "monday", "is_working": True}],
        )

    rollback_mock.assert_called_once()


def test_update_worker_availability_status_rolls_back_on_error(
    db_session, worker_profile, monkeypatch
):
    rollback_mock = mock_commit_failure(monkeypatch, db_session)

    with pytest.raises(RuntimeError, match="Database commit failed"):
        services.update_worker_availability_status(
            db_session, worker_profile, True
        )

    rollback_mock.assert_called_once()


def test_update_worker_pricing_rolls_back_on_error(
    db_session, worker_profile, monkeypatch
):
    rollback_mock = mock_commit_failure(monkeypatch, db_session)

    with pytest.raises(RuntimeError, match="Database commit failed"):
        services.update_worker_pricing(
            db_session,
            worker_profile,
            "hourly",
            250,
            "INR",
            "Basic rate",
        )

    rollback_mock.assert_called_once()
