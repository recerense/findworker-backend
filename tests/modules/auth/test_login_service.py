
import pytest

from app.modules.auth.credential_models import AccountCredential
from app.modules.auth.schemas import LoginRequest
from app.modules.auth.session_models import ClientType
from app.modules.auth.services.login_service import (
    ContactNotVerifiedError,
    InvalidCredentialsError,
    login_with_email,
)
from app.modules.auth.services.password_service import hash_password
from ipaddress import ip_address

def create_verified_customer(db_session, customer_account):
    """Prepare a verified account with a password credential."""

    customer_account.is_email_verified = True

    credential = AccountCredential(
        account_id=customer_account.id,
        password_hash=hash_password("Password123"),
    )

    db_session.add(credential)
    db_session.flush()

    return customer_account


def test_login_with_email_success(
    db_session,
    customer_account,
):
    create_verified_customer(db_session, customer_account)

    login = LoginRequest(
        email=customer_account.email,
        password="Password123",
        client_type=ClientType.MOBILE.value,
        account_type="CUSTOMER",
    )

    account, access_token, refresh_token = login_with_email(
        db_session,
        login,
        ip_address="127.0.0.1",
        user_agent="FindWorker Test Client",
    )

    assert account.id == customer_account.id
    assert access_token
    assert refresh_token

    from app.modules.auth.session_models import AuthSession

    session = db_session.query(AuthSession).filter_by(
        account_id=customer_account.id
    ).one()

    assert session.client_type == ClientType.MOBILE
    assert session.ip_address == ip_address("127.0.0.1")

def test_login_rejects_incorrect_password(
    db_session,
    customer_account,
):
    create_verified_customer(db_session, customer_account)

    login = LoginRequest(
        email=customer_account.email,
        password="WrongPassword123",
        account_type="CUSTOMER",
    )

    with pytest.raises(InvalidCredentialsError):
        login_with_email(db_session, login)


def test_login_rejects_unknown_email(db_session):
    login = LoginRequest(
        email="unknown@example.com",
        password="Password123",
        account_type="CUSTOMER",
    )

    with pytest.raises(InvalidCredentialsError):
        login_with_email(db_session, login)


def test_login_rejects_unverified_account(
    db_session,
    customer_account,
):
    credential = AccountCredential(
        account_id=customer_account.id,
        password_hash=hash_password("Password123"),
    )

    db_session.add(credential)
    db_session.flush()

    login = LoginRequest(
        email=customer_account.email,
        password="Password123",
        account_type="CUSTOMER",
    )

    with pytest.raises(ContactNotVerifiedError):
        login_with_email(db_session, login)


def test_login_rejects_inactive_account(
    db_session,
    customer_account,
):
    create_verified_customer(db_session, customer_account)
    customer_account.is_active = False

    login = LoginRequest(
        email=customer_account.email,
        password="Password123",
        account_type="CUSTOMER",
    )

    with pytest.raises(InvalidCredentialsError):
        login_with_email(db_session, login)



def test_customer_and_worker_login_with_shared_email(db_session):
    from app.modules.auth.models import Account, AccountType

    email = "shared-login@example.com"

    customer = Account(
        account_type=AccountType.CUSTOMER,
        email=email,
        is_email_verified=True,
    )

    worker = Account(
        account_type=AccountType.WORKER,
        email=email,
        is_email_verified=True,
    )

    db_session.add_all([customer, worker])
    db_session.flush()

    db_session.add_all([
        AccountCredential(
            account_id=customer.id,
            password_hash=hash_password("CustomerPass123"),
        ),
        AccountCredential(
            account_id=worker.id,
            password_hash=hash_password("WorkerPass123"),
        ),
    ])
    db_session.flush()

    customer_login = LoginRequest(
        account_type="CUSTOMER",
        email=email,
        password="CustomerPass123",
    )

    worker_login = LoginRequest(
        account_type="WORKER",
        email=email,
        password="WorkerPass123",
    )

    customer_result, _, _ = login_with_email(db_session, customer_login)
    worker_result, _, _ = login_with_email(db_session, worker_login)

    assert customer_result.id == customer.id
    assert worker_result.id == worker.id
    assert customer_result.id != worker_result.id


def test_customer_password_cannot_login_as_worker(db_session):
    from app.modules.auth.models import Account, AccountType

    email = "shared-password-test@example.com"

    customer = Account(
        account_type=AccountType.CUSTOMER,
        email=email,
        is_email_verified=True,
    )

    worker = Account(
        account_type=AccountType.WORKER,
        email=email,
        is_email_verified=True,
    )

    db_session.add_all([customer, worker])
    db_session.flush()

    db_session.add(
        AccountCredential(
            account_id=customer.id,
            password_hash=hash_password("CustomerPass123"),
        )
    )
    db_session.add(
        AccountCredential(
            account_id=worker.id,
            password_hash=hash_password("WorkerPass456"),
        )
    )
    db_session.flush()

    login = LoginRequest(
        account_type="WORKER",
        email=email,
        password="CustomerPass123",
    )

    with pytest.raises(InvalidCredentialsError):
        login_with_email(db_session, login)
