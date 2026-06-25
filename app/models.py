"""SQLAlchemy 数据模型。"""

import enum
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    JSON,
    DateTime,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.ext.asyncio import AsyncAttrs
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(AsyncAttrs, DeclarativeBase):
    """ORM 基类。"""

    pass


class OrderStatus(str, enum.Enum):
    """订单处理状态。"""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    REFUNDED = "refunded"


class Order(Base):
    """订单表。"""

    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("platform", "order_id", name="uix_platform_order"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    platform: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    order_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    buyer_nick: Mapped[Optional[str]] = mapped_column(String(100))
    buyer_open_uid: Mapped[Optional[str]] = mapped_column(String(100))
    buyer_phone: Mapped[Optional[str]] = mapped_column(String(20))
    buyer_email: Mapped[Optional[str]] = mapped_column(String(100))
    buyer_message: Mapped[Optional[str]] = mapped_column(String(500))
    raw_data: Mapped[Optional[dict]] = mapped_column(JSON)
    product_sku: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    product_name: Mapped[Optional[str]] = mapped_column(String(200))
    amount: Mapped[Optional[float]] = mapped_column(Numeric(10, 2))
    status: Mapped[str] = mapped_column(
        String(20), default=OrderStatus.PENDING.value, index=True
    )
    license_id: Mapped[Optional[str]] = mapped_column(String(50))
    license_key: Mapped[Optional[str]] = mapped_column(String(100))
    old_license_key: Mapped[Optional[str]] = mapped_column(String(100))
    refund_processed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    error_message: Mapped[Optional[str]] = mapped_column(String(500))
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class PolicyMapping(Base):
    """SKU 与 Keygen Policy 映射表。"""

    __tablename__ = "policy_mapping"
    __table_args__ = (
        UniqueConstraint("platform", "product_sku", name="uix_platform_sku"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    platform: Mapped[str] = mapped_column(String(20), nullable=False)
    product_sku: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    policy_id: Mapped[str] = mapped_column(String(50), nullable=False)
    policy_name: Mapped[Optional[str]] = mapped_column(String(100))
    duration: Mapped[int] = mapped_column(Integer, nullable=False)
    max_machines: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class OperationLog(Base):
    """操作日志表。"""

    __tablename__ = "operation_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[Optional[int]] = mapped_column(Integer, index=True)
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    request_data: Mapped[Optional[dict]] = mapped_column(JSON)
    response_data: Mapped[Optional[dict]] = mapped_column(JSON)
    error_message: Mapped[Optional[str]] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class PlatformToken(Base):
    """第三方平台 access_token / refresh_token 持久化表。"""

    __tablename__ = "platform_tokens"
    __table_args__ = (
        UniqueConstraint("platform", "token_type", name="uix_platform_token_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    platform: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    token_type: Mapped[str] = mapped_column(String(30), nullable=False)
    token_value: Mapped[str] = mapped_column(String(500), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
