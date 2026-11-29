
"""allow shared contacts across account types

Revision ID: 6bb7b3d3cb85
Revises: c51cc509fc78
"""

from alembic import op

# revision identifiers, used by Alembic.
revision = "6bb7b3d3cb85"
down_revision = "c51cc509fc78"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Remove global uniqueness constraints implemented as indexes.
    op.drop_index("ix_accounts_email", table_name="accounts")
    op.drop_index("ix_accounts_phone", table_name="accounts")

    # Enforce uniqueness separately for each account type.
    op.create_index(
        "uq_accounts_account_type_email",
        "accounts",
        ["account_type", "email"],
        unique=True,
    )
    op.create_index(
        "uq_accounts_account_type_phone",
        "accounts",
        ["account_type", "phone"],
        unique=True,
    )


def downgrade() -> None:
    # Restore the original global unique indexes.
    op.drop_index(
        "uq_accounts_account_type_email",
        table_name="accounts",
    )
    op.drop_index(
        "uq_accounts_account_type_phone",
        table_name="accounts",
    )

    op.create_index(
        "ix_accounts_email",
        "accounts",
        ["email"],
        unique=True,
    )
    op.create_index(
        "ix_accounts_phone",
        "accounts",
        ["phone"],
        unique=True,
    )
