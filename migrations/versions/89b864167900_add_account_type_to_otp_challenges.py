
"""add account type to otp challenges

Revision ID: 89b864167900
Revises: 6bb7b3d3cb85
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "89b864167900"
down_revision: Union[str, Sequence[str], None] = "6bb7b3d3cb85"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "otp_challenges",
        sa.Column(
            "account_type",
            postgresql.ENUM(
                "CUSTOMER",
                "WORKER",
                name="account_type",
                create_type=False,
            ),
            nullable=True,
        ),
    )

    op.execute(
        """
        UPDATE otp_challenges AS otp
        SET account_type = accounts.account_type
        FROM accounts
        WHERE otp.account_id = accounts.id
          AND otp.account_type IS NULL
        """
    )


def downgrade() -> None:
    op.drop_column("otp_challenges", "account_type")
