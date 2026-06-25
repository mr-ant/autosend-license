"""add platform_tokens

Revision ID: 002
Revises: 001
Create Date: 2026-06-25 23:12:44.095305

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "platform_tokens",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("platform", sa.String(length=20), nullable=False),
        sa.Column("token_type", sa.String(length=30), nullable=False),
        sa.Column("token_value", sa.String(length=500), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("platform", "token_type", name="uix_platform_token_type"),
    )
    op.create_index(
        op.f("ix_platform_tokens_platform"),
        "platform_tokens",
        ["platform"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_platform_tokens_platform"), table_name="platform_tokens")
    op.drop_table("platform_tokens")
