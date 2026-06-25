"""初始迁移：创建订单、策略映射、操作日志表。"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "orders",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("platform", sa.String(length=20), nullable=False),
        sa.Column("order_id", sa.String(length=50), nullable=False),
        sa.Column("buyer_nick", sa.String(length=100), nullable=True),
        sa.Column("buyer_open_uid", sa.String(length=100), nullable=True),
        sa.Column("buyer_phone", sa.String(length=20), nullable=True),
        sa.Column("buyer_email", sa.String(length=100), nullable=True),
        sa.Column("buyer_message", sa.String(length=500), nullable=True),
        sa.Column("raw_data", sa.JSON(), nullable=True),
        sa.Column("product_sku", sa.String(length=50), nullable=False),
        sa.Column("product_name", sa.String(length=200), nullable=True),
        sa.Column("amount", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("license_id", sa.String(length=50), nullable=True),
        sa.Column("license_key", sa.String(length=100), nullable=True),
        sa.Column("old_license_key", sa.String(length=100), nullable=True),
        sa.Column("refund_processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("retry_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("platform", "order_id", name="uix_platform_order"),
    )
    op.create_index(op.f("ix_orders_platform"), "orders", ["platform"], unique=False)
    op.create_index(op.f("ix_orders_order_id"), "orders", ["order_id"], unique=False)
    op.create_index(op.f("ix_orders_status"), "orders", ["status"], unique=False)
    op.create_index(
        op.f("ix_orders_product_sku"), "orders", ["product_sku"], unique=False
    )

    op.create_table(
        "policy_mapping",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("platform", sa.String(length=20), nullable=False),
        sa.Column("product_sku", sa.String(length=50), nullable=False),
        sa.Column("policy_id", sa.String(length=50), nullable=False),
        sa.Column("policy_name", sa.String(length=100), nullable=True),
        sa.Column("duration", sa.Integer(), nullable=False),
        sa.Column("max_machines", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("platform", "product_sku", name="uix_platform_sku"),
    )
    op.create_index(
        op.f("ix_policy_mapping_product_sku"),
        "policy_mapping",
        ["product_sku"],
        unique=False,
    )

    op.create_table(
        "operation_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("request_data", sa.JSON(), nullable=True),
        sa.Column("response_data", sa.JSON(), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("NOW()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_operation_logs_order_id"), "operation_logs", ["order_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_operation_logs_order_id"), table_name="operation_logs")
    op.drop_table("operation_logs")
    op.drop_index(op.f("ix_policy_mapping_product_sku"), table_name="policy_mapping")
    op.drop_table("policy_mapping")
    op.drop_index(op.f("ix_orders_product_sku"), table_name="orders")
    op.drop_index(op.f("ix_orders_status"), table_name="orders")
    op.drop_index(op.f("ix_orders_order_id"), table_name="orders")
    op.drop_index(op.f("ix_orders_platform"), table_name="orders")
    op.drop_table("orders")
