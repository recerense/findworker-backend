
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.auth.credential_models import AccountCredential
from app.modules.auth.models import Account, AccountType
from app.modules.auth.schemas import RegisterRequest
from app.modules.auth.services.password_service import hash_password


class RegistrationConflictError(Exception):
    """Raised when contact details already exist for this account type."""


def register_account(db: Session, registration: RegisterRequest) -> Account:
    """Register a Customer or Worker account independently.

    The caller is responsible for committing or rolling back.
    """

    email = (
        str(registration.email).strip().lower()
        if registration.email
        else None
    )

    phone = (
        registration.phone.strip()
        if registration.phone
        else None
    )

    if email is None and phone is None:
        raise ValueError("Email or phone number is required")

    account_type = AccountType(registration.account_type.value)

    if email:
        existing_email = db.execute(
            select(Account.id).where(
                Account.account_type == account_type,
                Account.email == email,
            )
        ).scalar_one_or_none()

        if existing_email is not None:
            raise RegistrationConflictError(
                f"Email is already registered for {account_type.value}"
            )

    if phone:
        existing_phone = db.execute(
            select(Account.id).where(
                Account.account_type == account_type,
                Account.phone == phone,
            )
        ).scalar_one_or_none()

        if existing_phone is not None:
            raise RegistrationConflictError(
                f"Phone number is already registered for {account_type.value}"
            )

    account = Account(
        account_type=account_type,
        email=email,
        phone=phone,
        is_active=True,
        is_email_verified=False,
        is_phone_verified=False,
    )

    db.add(account)
    db.flush()

    if registration.password:
        credential = AccountCredential(
            account_id=account.id,
            password_hash=hash_password(registration.password),
        )

        db.add(credential)
        db.flush()

    return account
