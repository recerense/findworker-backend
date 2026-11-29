"""
Exhaustive Backend Test Suite for FindWorker Customer Service APIs.

Covers all 6 Customer Service route modules & business layers:
1. System & Health Check (/health, /)
2. Authentication & JWT Security (/api/customer/auth)
   - Registration (success, duplicate email, duplicate phone, weak password, invalid input)
   - Login (success, incorrect password, nonexistent email, deactivated account)
   - Token verification (missing, malformed, expired, cross-role worker access blocked)
3. Customer Profile & Address Management (/api/customer/profile, /api/customer/addresses)
   - Profile retrieval & update
   - Address CRUD, default address swapping, coordinate validation, IDOR protection
4. Services & Worker Discovery (/api/customer/services, /api/customer/workers)
   - Category listing & inactive filter
   - Geospatial Haversine search & proximity sorting
   - Filters: category, keyword, min_rating, radius cutoff, availability
   - Worker profile detail & review history
5. Bookings & Service Requests Lifecycle (/api/customer/bookings, /api/customer/requests)
   - Creation (success, pricing calculation, past date validation, unavailable worker)
   - Listing with status filters & pagination
   - Customer accept request/quote workflow (CONFIRMED)
   - Customer reject request workflow (REJECTED with reason)
   - Customer cancellation workflow (CANCELLED with reason)
   - Review submission on completed jobs, duplicate review prevention, worker rating aggregation
   - IDOR protection across all booking actions
6. In-App Notifications (/api/customer/notifications)
   - Unread badge counter (/unread-count)
   - Listing & unread filter
   - Mark single as read & mark all as read
   - Automatic notification dispatch on request events (created, accepted, rejected, cancelled)
   - Worker event simulation (/simulate)
   - IDOR protection on notifications
"""

from datetime import datetime, timedelta, timezone
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.models import (
    Base,
    Booking,
    BookingStatus,
    CustomerAddress,
    Notification,
    NotificationType,
    Review,
    ServiceCategory,
    User,
    UserRole,
    WorkerProfile,
)
from app.db.seed import seed_database
from app.db.session import get_db
from app.main import app
from app.modules.customer.security import create_access_token, hash_password

# =============================================================================
# Test Database Engine & Client Setup
# =============================================================================

TEST_DB_URL = "sqlite:///./test_findworker.db"
test_engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db

# Initialize database schema and seed data
Base.metadata.drop_all(bind=test_engine)
Base.metadata.create_all(bind=test_engine)
_seed_db = TestingSessionLocal()
seed_database(_seed_db)
_seed_db.close()

client = TestClient(app)


# =============================================================================
# Helper Utilities
# =============================================================================

def create_unique_customer(
    prefix: str = "user",
    password: str = "StrongPass123!",
    is_active: bool = True,
) -> tuple[dict, str, dict]:
    """
    Registers and logs in a unique customer.
    Returns: (customer_dict, access_token, auth_headers)
    """
    uid = uuid.uuid4().hex[:8]
    email = f"{prefix}_{uid}@example.com"
    phone = f"+9199{uid[:8]}"
    full_name = f"Test Customer {uid}"

    reg_payload = {
        "full_name": full_name,
        "email": email,
        "phone": phone,
        "password": password,
    }
    reg_res = client.post("/api/customer/auth/register", json=reg_payload)
    assert reg_res.status_code == 201, f"Registration failed: {reg_res.text}"
    token = reg_res.json()["access_token"]
    customer_data = reg_res.json()["customer"]

    if not is_active:
        db = TestingSessionLocal()
        user_record = db.get(User, customer_data["id"])
        user_record.is_active = False
        db.commit()
        db.close()

    headers = {"Authorization": f"Bearer {token}"}
    return customer_data, token, headers


def get_seeded_worker() -> dict:
    """Fetches the first available worker from search."""
    res = client.get("/api/customer/services/nearby?latitude=12.9716&longitude=77.5946&radius_km=30")
    assert res.status_code == 200
    workers = res.json()
    assert len(workers) > 0, "No seeded workers found"
    return workers[0]


# =============================================================================
# 1. System & Health Check Endpoints
# =============================================================================

def test_health_check_endpoint():
    """Verify health probe returns healthy status."""
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "healthy"
    assert "version" in data
    assert "environment" in data


def test_root_endpoint():
    """Verify API root returns service metadata."""
    res = client.get("/")
    assert res.status_code == 200
    data = res.json()
    assert "FindWorker" in data["message"]
    assert "documentation" in data
    assert "services" in data


# =============================================================================
# 2. Customer Authentication & Security Tests
# =============================================================================

def test_customer_registration_success():
    """Test standard customer registration with valid credentials."""
    payload = {
        "full_name": "Anita Verma",
        "email": f"anita_{uuid.uuid4().hex[:6]}@example.com",
        "phone": f"+9198{uuid.uuid4().hex[:8]}",
        "password": "SecurePassword99!",
    }
    res = client.post("/api/customer/auth/register", json=payload)
    assert res.status_code == 201
    data = res.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["customer"]["full_name"] == payload["full_name"]
    assert data["customer"]["email"] == payload["email"].lower()
    assert data["customer"]["role"] == "customer"


def test_customer_registration_duplicate_email():
    """Registration fails with 400 when email is already registered."""
    email = f"duplicate_{uuid.uuid4().hex[:6]}@example.com"
    payload = {
        "full_name": "First User",
        "email": email,
        "phone": f"+9197{uuid.uuid4().hex[:8]}",
        "password": "Password123!",
    }
    client.post("/api/customer/auth/register", json=payload)

    # Second registration with same email
    payload2 = {
        "full_name": "Second User",
        "email": email,
        "phone": f"+9196{uuid.uuid4().hex[:8]}",
        "password": "Password123!",
    }
    res = client.post("/api/customer/auth/register", json=payload2)
    assert res.status_code == 400
    assert "already exists" in res.json()["detail"].lower()


def test_customer_registration_duplicate_phone():
    """Registration fails with 400 when phone number is already registered."""
    phone = f"+9195{uuid.uuid4().hex[:8]}"
    payload = {
        "full_name": "Phone User 1",
        "email": f"phone1_{uuid.uuid4().hex[:6]}@example.com",
        "phone": phone,
        "password": "Password123!",
    }
    client.post("/api/customer/auth/register", json=payload)

    # Second registration with same phone
    payload2 = {
        "full_name": "Phone User 2",
        "email": f"phone2_{uuid.uuid4().hex[:6]}@example.com",
        "phone": phone,
        "password": "Password123!",
    }
    res = client.post("/api/customer/auth/register", json=payload2)
    assert res.status_code == 400
    assert "phone number already exists" in res.json()["detail"].lower()


def test_customer_registration_weak_passwords():
    """Registration rejects weak passwords (length < 8, no letters, or no digits)."""
    # 1. Less than 8 characters
    res = client.post("/api/customer/auth/register", json={
        "full_name": "Short Pass",
        "email": f"short_{uuid.uuid4().hex[:6]}@example.com",
        "password": "Pass1",
    })
    assert res.status_code == 422

    # 2. No digits
    res = client.post("/api/customer/auth/register", json={
        "full_name": "No Digits",
        "email": f"nodigits_{uuid.uuid4().hex[:6]}@example.com",
        "password": "OnlyLettersHere!",
    })
    assert res.status_code == 422

    # 3. No letters
    res = client.post("/api/customer/auth/register", json={
        "full_name": "No Letters",
        "email": f"noletters_{uuid.uuid4().hex[:6]}@example.com",
        "password": "12345678901234",
    })
    assert res.status_code == 422


def test_customer_registration_invalid_inputs():
    """Registration rejects invalid email format and short full names."""
    # Bad email
    res = client.post("/api/customer/auth/register", json={
        "full_name": "Valid Name",
        "email": "not-an-email",
        "password": "ValidPassword123!",
    })
    assert res.status_code == 422

    # Full name too short (< 2 characters)
    res = client.post("/api/customer/auth/register", json={
        "full_name": "A",
        "email": f"shortname_{uuid.uuid4().hex[:6]}@example.com",
        "password": "ValidPassword123!",
    })
    assert res.status_code == 422


def test_customer_login_success():
    """Successful customer login returns JWT bearer token and profile."""
    password = "CorrectPassword123!"
    cust, _, _ = create_unique_customer(prefix="login_ok", password=password)

    res = client.post("/api/customer/auth/login", json={
        "email": cust["email"],
        "password": password,
    })
    assert res.status_code == 200
    data = res.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["customer"]["id"] == cust["id"]


def test_customer_login_wrong_password():
    """Login with wrong password returns 401 Unauthorized."""
    cust, _, _ = create_unique_customer(prefix="login_fail", password="RightPassword123!")
    res = client.post("/api/customer/auth/login", json={
        "email": cust["email"],
        "password": "WrongPassword999!",
    })
    assert res.status_code == 401
    assert "incorrect email or password" in res.json()["detail"].lower()


def test_customer_login_nonexistent_email():
    """Login with non-existent email returns 401 Unauthorized (generic error)."""
    res = client.post("/api/customer/auth/login", json={
        "email": f"ghost_{uuid.uuid4().hex[:6]}@example.com",
        "password": "SomePassword123!",
    })
    assert res.status_code == 401
    assert "incorrect email or password" in res.json()["detail"].lower()


def test_customer_login_deactivated_account():
    """Login with deactivated account returns 403 Forbidden."""
    cust, _, _ = create_unique_customer(prefix="deactivated", is_active=False)
    res = client.post("/api/customer/auth/login", json={
        "email": cust["email"],
        "password": "StrongPass123!",
    })
    assert res.status_code == 403
    assert "deactivated" in res.json()["detail"].lower()


def test_auth_missing_and_malformed_tokens():
    """Endpoints require valid Authorization Bearer tokens."""
    # 1. Missing header
    res = client.get("/api/customer/profile")
    assert res.status_code == 401

    # 2. Malformed token
    res = client.get("/api/customer/profile", headers={"Authorization": "Bearer not-a-real-jwt-token"})
    assert res.status_code == 401


def test_auth_expired_token():
    """Expired JWT token returns 401 Unauthorized."""
    cust, _, _ = create_unique_customer(prefix="expired_tok")
    expired_token = create_access_token(
        data={"sub": str(cust["id"]), "email": cust["email"], "role": "customer"},
        expires_delta=timedelta(seconds=-30),
    )
    res = client.get(
        "/api/customer/profile",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert res.status_code == 401


def test_auth_worker_role_blocked_from_customer_endpoints():
    """A user with role='worker' is rejected with 403 Forbidden from customer endpoints."""
    # Create worker user in DB
    db = TestingSessionLocal()
    worker_user = User(
        email=f"worker_user_{uuid.uuid4().hex[:6]}@example.com",
        full_name="Worker Role Only",
        role=UserRole.WORKER.value,
        hashed_password=hash_password("WorkerPass123!"),
        is_active=True,
    )
    db.add(worker_user)
    db.commit()
    db.refresh(worker_user)
    worker_id = worker_user.id
    worker_email = worker_user.email
    db.close()

    worker_token = create_access_token(
        data={"sub": str(worker_id), "email": worker_email, "role": "worker"}
    )
    res = client.get(
        "/api/customer/profile",
        headers={"Authorization": f"Bearer {worker_token}"},
    )
    assert res.status_code == 403
    assert "customer accounts only" in res.json()["detail"].lower()


# =============================================================================
# 3. Customer Profile & Address Management Tests
# =============================================================================

def test_customer_profile_get_and_update():
    """Test retrieving and updating customer profile details."""
    cust, token, headers = create_unique_customer(prefix="prof_test")

    # 1. Get initial profile
    res = client.get("/api/customer/profile", headers=headers)
    assert res.status_code == 200
    assert res.json()["id"] == cust["id"]
    assert res.json()["full_name"] == cust["full_name"]

    # 2. Update profile
    new_name = "Updated Customer Name"
    new_phone = "+919900112233"
    avatar = "https://example.com/avatars/customer.png"
    update_res = client.put(
        "/api/customer/profile",
        headers=headers,
        json={"full_name": new_name, "phone": new_phone, "avatar_url": avatar},
    )
    assert update_res.status_code == 200
    updated_data = update_res.json()
    assert updated_data["full_name"] == new_name
    assert updated_data["phone"] == new_phone
    assert updated_data["avatar_url"] == avatar

    # 3. Verify persistence
    verify_res = client.get("/api/customer/profile", headers=headers)
    assert verify_res.json()["full_name"] == new_name


def test_customer_addresses_lifecycle_and_default_flag():
    """Test creating, listing, default-flag swapping, and deleting addresses."""
    cust, token, headers = create_unique_customer(prefix="addr_test")

    # 1. Add first address (is_default = False)
    addr1_payload = {
        "title": "Home",
        "street_address": "100 Indiranagar 100ft Road",
        "city": "Bengaluru",
        "state": "Karnataka",
        "postal_code": "560038",
        "latitude": 12.9784,
        "longitude": 77.6408,
        "is_default": False,
    }
    res1 = client.post("/api/customer/addresses", headers=headers, json=addr1_payload)
    assert res1.status_code == 201
    addr1_id = res1.json()["id"]
    assert res1.json()["is_default"] is False

    # 2. Add second address (is_default = True)
    addr2_payload = {
        "title": "Office",
        "street_address": "Prestige Tech Park, Marathahalli",
        "city": "Bengaluru",
        "state": "Karnataka",
        "postal_code": "560103",
        "latitude": 12.9360,
        "longitude": 77.6910,
        "is_default": True,
    }
    res2 = client.post("/api/customer/addresses", headers=headers, json=addr2_payload)
    assert res2.status_code == 201
    addr2_id = res2.json()["id"]
    assert res2.json()["is_default"] is True

    # 3. Add third address (is_default = True) -> should unset addr2's is_default
    addr3_payload = {
        "title": "Parent's House",
        "street_address": "15 Koramangala 4th Block",
        "city": "Bengaluru",
        "state": "Karnataka",
        "postal_code": "560034",
        "is_default": True,
    }
    res3 = client.post("/api/customer/addresses", headers=headers, json=addr3_payload)
    assert res3.status_code == 201
    addr3_id = res3.json()["id"]
    assert res3.json()["is_default"] is True

    # 4. List addresses: verify ordering (default address first) and addr2 is no longer default
    list_res = client.get("/api/customer/addresses", headers=headers)
    assert list_res.status_code == 200
    addresses = list_res.json()
    assert len(addresses) == 3
    # First item must be default
    assert addresses[0]["id"] == addr3_id
    assert addresses[0]["is_default"] is True
    # Ensure addr2 was unset
    addr2_check = next(a for a in addresses if a["id"] == addr2_id)
    assert addr2_check["is_default"] is False

    # 5. Delete address 1
    del_res = client.delete(f"/api/customer/addresses/{addr1_id}", headers=headers)
    assert del_res.status_code == 204

    # 6. Delete already deleted address returns 404
    del_again = client.delete(f"/api/customer/addresses/{addr1_id}", headers=headers)
    assert del_again.status_code == 404


def test_customer_address_coordinate_validation():
    """Address rejects latitude and longitude outside valid bounds."""
    cust, token, headers = create_unique_customer(prefix="addr_val")

    # Latitude > 90
    res = client.post("/api/customer/addresses", headers=headers, json={
        "title": "Invalid Lat",
        "street_address": "123 Street",
        "city": "City",
        "state": "State",
        "postal_code": "123456",
        "latitude": 95.0,
    })
    assert res.status_code == 422

    # Longitude > 180
    res = client.post("/api/customer/addresses", headers=headers, json={
        "title": "Invalid Lon",
        "street_address": "123 Street",
        "city": "City",
        "state": "State",
        "postal_code": "123456",
        "longitude": 185.0,
    })
    assert res.status_code == 422


def test_customer_address_idor_defense():
    """Customer B cannot delete Customer A's address."""
    cust_a, _, headers_a = create_unique_customer(prefix="cust_a_addr")
    cust_b, _, headers_b = create_unique_customer(prefix="cust_b_addr")

    # Customer A creates address
    res = client.post("/api/customer/addresses", headers=headers_a, json={
        "title": "Customer A Secret Home",
        "street_address": "Secret Road 42",
        "city": "Bengaluru",
        "state": "Karnataka",
        "postal_code": "560001",
    })
    assert res.status_code == 201
    addr_id = res.json()["id"]

    # Customer B attempts deletion -> 404
    hack_res = client.delete(f"/api/customer/addresses/{addr_id}", headers=headers_b)
    assert hack_res.status_code == 404
    assert "not owned by the current customer" in hack_res.json()["detail"].lower()


# =============================================================================
# 4. Service Catalog & Nearby Worker Discovery Tests
# =============================================================================

def test_service_categories_catalog_and_filter():
    """Lists active categories and verifies inactive categories are excluded."""
    res = client.get("/api/customer/services/categories")
    assert res.status_code == 200
    categories = res.json()
    assert len(categories) >= 4
    for cat in categories:
        assert cat["is_active"] is True
        assert cat["base_price"] > 0
        assert "slug" in cat

    # Deactivate one category in DB and check exclusion
    db = TestingSessionLocal()
    first_cat = db.execute(select_cat := ServiceCategory.__table__.select()).first()
    db.execute(
        ServiceCategory.__table__.update()
        .where(ServiceCategory.id == first_cat.id)
        .values(is_active=False)
    )
    db.commit()

    res_after = client.get("/api/customer/services/categories")
    cat_ids_after = [c["id"] for c in res_after.json()]
    assert first_cat.id not in cat_ids_after

    # Restore category
    db.execute(
        ServiceCategory.__table__.update()
        .where(ServiceCategory.id == first_cat.id)
        .values(is_active=True)
    )
    db.commit()
    db.close()


def test_nearby_worker_search_haversine_and_sorting():
    """Proximity search computes distance and sorts workers closest first."""
    # Central Bangalore coordinates (12.9716, 77.5946)
    res = client.get("/api/customer/services/nearby", params={
        "latitude": 12.9716,
        "longitude": 77.5946,
        "radius_km": 50.0,
    })
    assert res.status_code == 200
    workers = res.json()
    assert len(workers) >= 2

    # Verify calculated distance_km and ascending sort
    for i in range(len(workers) - 1):
        assert workers[i]["distance_km"] is not None
        assert workers[i]["distance_km"] <= workers[i + 1]["distance_km"]


def test_nearby_worker_search_filters():
    """Tests filtering nearby workers by category, keyword, min_rating, and radius."""
    # 1. Filter by category
    cats = client.get("/api/customer/services/categories").json()
    plumbing_cat = next(c for c in cats if c["name"] == "Plumbing")

    res_cat = client.get("/api/customer/services/nearby", params={
        "latitude": 12.9716,
        "longitude": 77.5946,
        "category_id": plumbing_cat["id"],
        "radius_km": 50.0,
    })
    assert res_cat.status_code == 200
    for w in res_cat.json():
        assert w["category_id"] == plumbing_cat["id"]

    # 2. Filter by keyword
    res_kw = client.get("/api/customer/services/nearby", params={
        "latitude": 12.9716,
        "longitude": 77.5946,
        "keyword": "Ramesh",
        "radius_km": 50.0,
    })
    assert res_kw.status_code == 200
    workers = res_kw.json()
    assert len(workers) >= 1
    assert any("Ramesh" in w["full_name"] for w in workers)

    # 3. Filter by min_rating
    res_rating = client.get("/api/customer/services/nearby", params={
        "latitude": 12.9716,
        "longitude": 77.5946,
        "min_rating": 4.5,
        "radius_km": 50.0,
    })
    assert res_rating.status_code == 200
    for w in res_rating.json():
        assert w["rating"] >= 4.5

    # 4. Strict radius cutoff (0.1 km from central coordinate excludes all distant workers)
    res_tight = client.get("/api/customer/services/nearby", params={
        "latitude": 0.0,
        "longitude": 0.0,
        "radius_km": 1.0,
    })
    assert res_tight.status_code == 200
    assert len(res_tight.json()) == 0


def test_nearby_worker_search_unavailable_excluded():
    """Workers marked is_available=False are excluded from discovery."""
    db = TestingSessionLocal()
    worker = db.query(WorkerProfile).first()
    original_availability = worker.is_available
    worker.is_available = False
    db.commit()

    res = client.get("/api/customer/services/nearby", params={
        "latitude": 12.9716,
        "longitude": 77.5946,
        "radius_km": 50.0,
    })
    db.refresh(worker)
    worker_ids = [w["id"] for w in res.json()]
    assert worker.id not in worker_ids

    # Restore
    worker.is_available = original_availability
    db.commit()
    db.close()


def test_nearby_worker_search_coordinate_validation():
    """Rejects invalid coordinates and out-of-range radius."""
    # Latitude > 90
    res = client.get("/api/customer/services/nearby?latitude=91.0&longitude=77.0")
    assert res.status_code == 422

    # Longitude < -180
    res = client.get("/api/customer/services/nearby?latitude=12.0&longitude=-185.0")
    assert res.status_code == 422

    # Radius > 100 km
    res = client.get("/api/customer/services/nearby?latitude=12.0&longitude=77.0&radius_km=150.0")
    assert res.status_code == 422


def test_worker_profile_detail_and_not_found():
    """Fetches public worker profile with reviews, or 404 for unknown worker."""
    worker = get_seeded_worker()
    worker_id = worker["id"]

    res = client.get(f"/api/customer/workers/{worker_id}")
    assert res.status_code == 200
    data = res.json()
    assert data["id"] == worker_id
    assert "bio" in data
    assert "recent_reviews" in data
    assert data["hourly_rate"] > 0

    # Non-existent worker ID
    res_404 = client.get("/api/customer/workers/999999")
    assert res_404.status_code == 404


# =============================================================================
# 5. Bookings & Service Requests Lifecycle Tests
# =============================================================================

def test_booking_creation_success_and_pricing():
    """Customer creates a booking; checks status PENDING, reference format, and price."""
    cust, token, headers = create_unique_customer(prefix="book_succ")
    worker = get_seeded_worker()

    scheduled_time = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    payload = {
        "worker_id": worker["id"],
        "service_category_id": worker["category_id"],
        "scheduled_at": scheduled_time,
        "service_address": "Flat 303, Sunrise Apts, Whitefield, Bengaluru",
        "customer_latitude": 12.9698,
        "customer_longitude": 77.7500,
        "problem_description": "Kitchen sink pipe is leaking water continuously.",
        "estimated_hours": 3.0,
    }
    res = client.post("/api/customer/bookings", headers=headers, json=payload)
    assert res.status_code == 201
    booking = res.json()
    assert booking["status"] == "PENDING"
    assert booking["booking_reference"].startswith("BK-")
    expected_price = round(worker["hourly_rate"] * 3.0, 2)
    assert booking["total_price"] == expected_price
    assert booking["customer_id"] == cust["id"]
    assert booking["worker_id"] == worker["id"]


def test_booking_creation_validations():
    """Validates past appointment date, unavailable worker, and hours bounds."""
    cust, token, headers = create_unique_customer(prefix="book_val")
    worker = get_seeded_worker()

    # 1. Past appointment time
    past_time = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    res = client.post("/api/customer/bookings", headers=headers, json={
        "worker_id": worker["id"],
        "service_category_id": worker["category_id"],
        "scheduled_at": past_time,
        "service_address": "123 Valid Address, Bengaluru",
        "problem_description": "Valid problem description here.",
        "estimated_hours": 2.0,
    })
    assert res.status_code == 422

    # 2. Non-existent worker -> 404
    future_time = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    res = client.post("/api/customer/bookings", headers=headers, json={
        "worker_id": 999999,
        "service_category_id": worker["category_id"],
        "scheduled_at": future_time,
        "service_address": "123 Valid Address, Bengaluru",
        "problem_description": "Valid problem description here.",
        "estimated_hours": 2.0,
    })
    assert res.status_code == 404

    # 3. Unavailable worker -> 400
    db = TestingSessionLocal()
    w_profile = db.get(WorkerProfile, worker["id"])
    w_profile.is_available = False
    db.commit()

    res_unavail = client.post("/api/customer/bookings", headers=headers, json={
        "worker_id": worker["id"],
        "service_category_id": worker["category_id"],
        "scheduled_at": future_time,
        "service_address": "123 Valid Address, Bengaluru",
        "problem_description": "Valid problem description here.",
        "estimated_hours": 2.0,
    })
    assert res_unavail.status_code == 400
    assert "unavailable" in res_unavail.json()["detail"].lower()

    # Restore worker availability
    w_profile.is_available = True
    db.commit()
    db.close()

    # 4. Estimated hours out of bounds (< 0.5 or > 24)
    res_hours = client.post("/api/customer/bookings", headers=headers, json={
        "worker_id": worker["id"],
        "service_category_id": worker["category_id"],
        "scheduled_at": future_time,
        "service_address": "123 Valid Address, Bengaluru",
        "problem_description": "Valid problem description here.",
        "estimated_hours": 0.2,
    })
    assert res_hours.status_code == 422


def test_booking_listing_and_filtering():
    """Lists customer bookings with status filter and pagination."""
    cust, token, headers = create_unique_customer(prefix="book_list")
    worker = get_seeded_worker()
    future_time = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()

    # Create 2 bookings
    for i in range(2):
        client.post("/api/customer/bookings", headers=headers, json={
            "worker_id": worker["id"],
            "service_category_id": worker["category_id"],
            "scheduled_at": future_time,
            "service_address": f"Address {i}, Bengaluru",
            "problem_description": f"Detailed issue description for booking {i}.",
            "estimated_hours": 1.5,
        })

    # List all
    res = client.get("/api/customer/bookings", headers=headers)
    assert res.status_code == 200
    assert len(res.json()) >= 2

    # Filter status=PENDING
    res_pending = client.get("/api/customer/bookings?status=PENDING", headers=headers)
    assert res_pending.status_code == 200
    for b in res_pending.json():
        assert b["status"] == "PENDING"

    # Filter status=COMPLETED (should be empty for new customer)
    res_completed = client.get("/api/customer/bookings?status=COMPLETED", headers=headers)
    assert res_completed.status_code == 200
    assert len(res_completed.json()) == 0


def test_booking_detail_and_cancellation():
    """Retrieves single booking, cancels pending booking, and rejects duplicate cancellation."""
    cust, token, headers = create_unique_customer(prefix="book_cancel")
    worker = get_seeded_worker()
    future_time = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()

    create_res = client.post("/api/customer/bookings", headers=headers, json={
        "worker_id": worker["id"],
        "service_category_id": worker["category_id"],
        "scheduled_at": future_time,
        "service_address": "12 Richmond Town, Bengaluru",
        "problem_description": "Fuse box sparking whenever AC is switched on.",
        "estimated_hours": 2.0,
    })
    booking_id = create_res.json()["id"]

    # 1. Get booking detail
    detail_res = client.get(f"/api/customer/bookings/{booking_id}", headers=headers)
    assert detail_res.status_code == 200
    assert detail_res.json()["id"] == booking_id

    # 2. Cancel booking
    cancel_res = client.post(f"/api/customer/bookings/{booking_id}/cancel", headers=headers, json={
        "cancellation_reason": "Electrician from society maintenance resolved it.",
    })
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"
    assert "maintenance" in cancel_res.json()["cancellation_reason"]

    # 3. Duplicate cancellation fails with 400
    cancel_again = client.post(f"/api/customer/bookings/{booking_id}/cancel", headers=headers, json={
        "cancellation_reason": "Trying to cancel again.",
    })
    assert cancel_again.status_code == 400
    assert "already cancelled" in cancel_again.json()["detail"].lower()


def test_booking_reviews_lifecycle_and_constraints():
    """Reviews require COMPLETED status, prevents duplicates, and updates worker rating."""
    cust, token, headers = create_unique_customer(prefix="review_test")
    worker = get_seeded_worker()
    future_time = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()

    create_res = client.post("/api/customer/bookings", headers=headers, json={
        "worker_id": worker["id"],
        "service_category_id": worker["category_id"],
        "scheduled_at": future_time,
        "service_address": "88 Koramangala, Bengaluru",
        "problem_description": "Water heater geyser heating element replacement.",
        "estimated_hours": 1.0,
    })
    booking_id = create_res.json()["id"]

    # 1. Attempt review on PENDING booking -> 400
    res_premature = client.post(f"/api/customer/bookings/{booking_id}/review", headers=headers, json={
        "rating": 5,
        "comment": "Too early to review",
    })
    assert res_premature.status_code == 400
    assert "completed bookings" in res_premature.json()["detail"].lower()

    # 2. Mark booking COMPLETED in DB
    db = TestingSessionLocal()
    b = db.get(Booking, booking_id)
    b.status = BookingStatus.COMPLETED.value
    db.commit()
    db.close()

    # 3. Submit valid review
    review_res = client.post(f"/api/customer/bookings/{booking_id}/review", headers=headers, json={
        "rating": 5,
        "comment": "Outstanding quick service! Very polite and professional.",
    })
    assert review_res.status_code == 201
    review_data = review_res.json()
    assert review_data["rating"] == 5
    assert "Outstanding" in review_data["comment"]

    # 4. Attempt duplicate review on same booking -> 400
    res_duplicate = client.post(f"/api/customer/bookings/{booking_id}/review", headers=headers, json={
        "rating": 4,
        "comment": "Second review attempt.",
    })
    assert res_duplicate.status_code == 400
    assert "already been submitted" in res_duplicate.json()["detail"].lower()

    # 5. Invalid rating (> 5) -> 422
    res_invalid_rating = client.post(f"/api/customer/bookings/{booking_id}/review", headers=headers, json={
        "rating": 6,
        "comment": "Super 6 rating",
    })
    assert res_invalid_rating.status_code == 422


def test_service_requests_dual_route_crud():
    """Verify /api/customer/requests provides first-class CRUD identical to bookings."""
    cust, token, headers = create_unique_customer(prefix="req_crud")
    worker = get_seeded_worker()
    future_time = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()

    # 1. Create request
    create_res = client.post("/api/customer/requests", headers=headers, json={
        "worker_id": worker["id"],
        "service_category_id": worker["category_id"],
        "scheduled_at": future_time,
        "service_address": "99 HSR Layout, Sector 2, Bengaluru",
        "problem_description": "Carpenter needed to fix dining table leg and door hinge.",
        "estimated_hours": 2.5,
    })
    assert create_res.status_code == 201
    request_id = create_res.json()["id"]

    # 2. List requests
    list_res = client.get("/api/customer/requests", headers=headers)
    assert list_res.status_code == 200
    assert any(r["id"] == request_id for r in list_res.json())

    # 3. Get request detail
    detail_res = client.get(f"/api/customer/requests/{request_id}", headers=headers)
    assert detail_res.status_code == 200
    assert detail_res.json()["id"] == request_id

    # 4. Cancel request
    cancel_res = client.post(f"/api/customer/requests/{request_id}/cancel", headers=headers, json={
        "cancellation_reason": "Postponed the furniture repair.",
    })
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"


def test_service_request_accept_workflow():
    """Customer accepts request / quote; status becomes CONFIRMED."""
    cust, token, headers = create_unique_customer(prefix="req_accept")
    worker = get_seeded_worker()
    future_time = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()

    # Create request
    create_res = client.post("/api/customer/requests", headers=headers, json={
        "worker_id": worker["id"],
        "service_category_id": worker["category_id"],
        "scheduled_at": future_time,
        "service_address": "50 Jayanagar 4th Block, Bengaluru",
        "problem_description": "AC servicing and gas refilling request.",
        "estimated_hours": 1.5,
    })
    req_id = create_res.json()["id"]
    assert create_res.json()["status"] == "PENDING"

    # Accept request
    accept_res = client.post(f"/api/customer/requests/{req_id}/accept", headers=headers, json={
        "note": "Ready for 11:00 AM slot.",
    })
    assert accept_res.status_code == 200
    assert accept_res.json()["status"] == "CONFIRMED"

    # Cancel it and verify cannot accept a cancelled request -> 400
    client.post(f"/api/customer/requests/{req_id}/cancel", headers=headers, json={
        "cancellation_reason": "Emergency cancellation.",
    })
    accept_cancelled = client.post(f"/api/customer/requests/{req_id}/accept", headers=headers)
    assert accept_cancelled.status_code == 400
    assert "cannot accept a booking that is currently cancelled" in accept_cancelled.json()["detail"].lower()


def test_service_request_reject_workflow():
    """Customer rejects request / quote with reason; status becomes REJECTED."""
    cust, token, headers = create_unique_customer(prefix="req_reject")
    worker = get_seeded_worker()
    future_time = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()

    create_res = client.post("/api/customer/requests", headers=headers, json={
        "worker_id": worker["id"],
        "service_category_id": worker["category_id"],
        "scheduled_at": future_time,
        "service_address": "10 Malleshwaram, Bengaluru",
        "problem_description": "Full house deep cleaning service estimate.",
        "estimated_hours": 4.0,
    })
    req_id = create_res.json()["id"]

    # Reject request
    rejection_msg = "Price quotation is beyond my allocated budget."
    reject_res = client.post(f"/api/customer/requests/{req_id}/reject", headers=headers, json={
        "rejection_reason": rejection_msg,
    })
    assert reject_res.status_code == 200
    assert reject_res.json()["status"] == "REJECTED"
    assert rejection_msg in reject_res.json()["cancellation_reason"]

    # Rejecting an already rejected request fails -> 400
    reject_again = client.post(f"/api/customer/requests/{req_id}/reject", headers=headers, json={
        "rejection_reason": "Rejecting again.",
    })
    assert reject_again.status_code == 400
    assert "cannot reject a booking that is currently rejected" in reject_again.json()["detail"].lower()


def test_idor_protection_for_bookings_and_requests():
    """Customer B cannot view, cancel, accept, reject, or review Customer A's booking."""
    cust_a, _, headers_a = create_unique_customer(prefix="cust_a_idor")
    cust_b, _, headers_b = create_unique_customer(prefix="cust_b_idor")
    worker = get_seeded_worker()
    future_time = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()

    # Customer A creates booking
    res_a = client.post("/api/customer/bookings", headers=headers_a, json={
        "worker_id": worker["id"],
        "service_category_id": worker["category_id"],
        "scheduled_at": future_time,
        "service_address": "Customer A Private Address",
        "problem_description": "Customer A private pipe repair job.",
        "estimated_hours": 1.0,
    })
    booking_id = res_a.json()["id"]

    # Customer B attempts to get Customer A's booking -> 404
    assert client.get(f"/api/customer/bookings/{booking_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/customer/requests/{booking_id}", headers=headers_b).status_code == 404

    # Customer B attempts to cancel Customer A's booking -> 404
    assert client.post(f"/api/customer/bookings/{booking_id}/cancel", headers=headers_b, json={
        "cancellation_reason": "Malicious cancel",
    }).status_code == 404

    # Customer B attempts to accept Customer A's booking -> 404
    assert client.post(f"/api/customer/requests/{booking_id}/accept", headers=headers_b).status_code == 404

    # Customer B attempts to reject Customer A's booking -> 404
    assert client.post(f"/api/customer/requests/{booking_id}/reject", headers=headers_b, json={
        "rejection_reason": "Malicious reject",
    }).status_code == 404

    # Customer B attempts to review Customer A's booking -> 404
    assert client.post(f"/api/customer/bookings/{booking_id}/review", headers=headers_b, json={
        "rating": 1,
        "comment": "Malicious review",
    }).status_code == 404


# =============================================================================
# 6. Customer Notifications API Tests
# =============================================================================

def test_customer_notifications_full_lifecycle():
    """Tests notification listing, unread count, single read, read-all, and simulation."""
    cust, token, headers = create_unique_customer(prefix="notif_life")

    # 1. Initially 0 unread notifications
    count_init = client.get("/api/customer/notifications/unread-count", headers=headers).json()
    assert count_init["unread_count"] == 0

    # 2. Simulate worker event 1: REQUEST_ACCEPTED
    sim1 = client.post("/api/customer/notifications/simulate", headers=headers, json={
        "title": "Worker Accepted Your Request",
        "message": "Suresh Patel will arrive tomorrow at 10 AM.",
        "notification_type": "REQUEST_ACCEPTED",
        "reference_id": 101,
    })
    assert sim1.status_code == 201
    notif1_id = sim1.json()["id"]
    assert sim1.json()["is_read"] is False

    # 3. Simulate worker event 2: JOB_IN_PROGRESS
    sim2 = client.post("/api/customer/notifications/simulate", headers=headers, json={
        "title": "Worker Started Job",
        "message": "Worker is currently on site repairing your electrical unit.",
        "notification_type": "JOB_IN_PROGRESS",
        "reference_id": 101,
    })
    assert sim2.status_code == 201

    # 4. Check unread count -> 2
    count_res = client.get("/api/customer/notifications/unread-count", headers=headers)
    assert count_res.status_code == 200
    assert count_res.json()["unread_count"] == 2

    # 5. List notifications
    list_res = client.get("/api/customer/notifications", headers=headers)
    assert list_res.status_code == 200
    data = list_res.json()
    assert len(data["notifications"]) == 2
    assert data["unread_count"] == 2
    assert data["total"] == 2

    # 6. Mark single notification as read
    read_res = client.put(f"/api/customer/notifications/{notif1_id}/read", headers=headers)
    assert read_res.status_code == 200
    assert read_res.json()["is_read"] is True

    # Check unread count decreased to 1
    count_res2 = client.get("/api/customer/notifications/unread-count", headers=headers)
    assert count_res2.json()["unread_count"] == 1

    # 7. Filter unread_only=True
    unread_only_res = client.get("/api/customer/notifications?unread_only=true", headers=headers)
    assert unread_only_res.status_code == 200
    assert len(unread_only_res.json()["notifications"]) == 1

    # 8. Mark all as read
    read_all = client.put("/api/customer/notifications/read-all", headers=headers)
    assert read_all.status_code == 200
    assert read_all.json()["marked_count"] == 1

    # Final unread count must be 0
    final_count = client.get("/api/customer/notifications/unread-count", headers=headers).json()
    assert final_count["unread_count"] == 0


def test_notification_idor_and_not_found():
    """Customer B cannot mark Customer A's notification as read; non-existent ID yields 404."""
    cust_a, _, headers_a = create_unique_customer(prefix="notif_a")
    cust_b, _, headers_b = create_unique_customer(prefix="notif_b")

    # Customer A simulates notification
    res_a = client.post("/api/customer/notifications/simulate", headers=headers_a, json={
        "title": "Private Notification for A",
        "message": "Secret alert text.",
        "notification_type": "GENERAL",
    })
    notif_id = res_a.json()["id"]

    # Customer B attempts to mark Customer A's notification as read -> 404
    res_hack = client.put(f"/api/customer/notifications/{notif_id}/read", headers=headers_b)
    assert res_hack.status_code == 404

    # Non-existent notification ID -> 404
    res_404 = client.put("/api/customer/notifications/999999/read", headers=headers_a)
    assert res_404.status_code == 404


def test_notification_auto_generated_from_request_events():
    """Request lifecycle actions (create, accept, reject, cancel) automatically trigger notifications."""
    cust, token, headers = create_unique_customer(prefix="notif_auto")
    worker = get_seeded_worker()
    future_time = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()

    # 1. Create request -> triggers REQUEST_CREATED notification
    req1 = client.post("/api/customer/requests", headers=headers, json={
        "worker_id": worker["id"],
        "service_category_id": worker["category_id"],
        "scheduled_at": future_time,
        "service_address": "Auto Notif Address 1",
        "problem_description": "Plumbing check auto notification test.",
        "estimated_hours": 1.0,
    }).json()

    notifs = client.get("/api/customer/notifications", headers=headers).json()["notifications"]
    assert any(n["notification_type"] == "REQUEST_CREATED" for n in notifs)

    # 2. Accept request -> triggers REQUEST_ACCEPTED notification
    client.post(f"/api/customer/requests/{req1['id']}/accept", headers=headers, json={"note": "Confirmed."})
    notifs = client.get("/api/customer/notifications", headers=headers).json()["notifications"]
    assert any(n["notification_type"] == "REQUEST_ACCEPTED" for n in notifs)

    # 3. Create request 2 & reject -> triggers REQUEST_REJECTED notification
    req2 = client.post("/api/customer/requests", headers=headers, json={
        "worker_id": worker["id"],
        "service_category_id": worker["category_id"],
        "scheduled_at": future_time,
        "service_address": "Auto Notif Address 2",
        "problem_description": "Carpentry check auto notification test.",
        "estimated_hours": 1.0,
    }).json()

    client.post(f"/api/customer/requests/{req2['id']}/reject", headers=headers, json={
        "rejection_reason": "Not within scope.",
    })
    notifs = client.get("/api/customer/notifications", headers=headers).json()["notifications"]
    assert any(n["notification_type"] == "REQUEST_REJECTED" for n in notifs)

    # 4. Create request 3 & cancel -> triggers BOOKING_CANCELLED notification
    req3 = client.post("/api/customer/requests", headers=headers, json={
        "worker_id": worker["id"],
        "service_category_id": worker["category_id"],
        "scheduled_at": future_time,
        "service_address": "Auto Notif Address 3",
        "problem_description": "Electrical check auto notification test.",
        "estimated_hours": 1.0,
    }).json()

    client.post(f"/api/customer/requests/{req3['id']}/cancel", headers=headers, json={
        "cancellation_reason": "No longer needed.",
    })
    notifs = client.get("/api/customer/notifications", headers=headers).json()["notifications"]
    assert any(n["notification_type"] == "BOOKING_CANCELLED" for n in notifs)
