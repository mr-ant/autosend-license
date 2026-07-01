"""订单处理核心逻辑。"""

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.models import OperationLog, Order, OrderStatus, PolicyMapping
from app.services.keygen import KeygenClient
from app.services.notification import LicenseInfo, NotificationService
from app.services.taobao import extract_license_key
from app.utils.alerting import AlertService
from app.utils.logger import get_logger

logger = get_logger(__name__)


class OrderProcessingError(Exception):
    """订单处理异常。"""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class OrderService:
    """订单处理服务。"""

    def __init__(
        self,
        db: AsyncSession,
        settings: Optional[Settings] = None,
        keygen: Optional[KeygenClient] = None,
        notifier: Optional[NotificationService] = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.keygen = keygen or KeygenClient(self.settings)
        self.notifier = notifier or NotificationService(self.settings, db=db)
        self.alerting = AlertService(self.settings)

    async def get_or_create_order(self, order_data: dict[str, Any]) -> Order:
        """根据平台订单号获取或创建订单。"""
        result = await self.db.execute(
            select(Order).where(
                Order.platform == order_data["platform"],
                Order.order_id == order_data["order_id"],
            )
        )
        order = result.scalar_one_or_none()

        if order is None:
            order = Order(
                platform=order_data["platform"],
                order_id=order_data["order_id"],
                buyer_nick=order_data.get("buyer_nick"),
                buyer_open_uid=order_data.get("buyer_open_uid"),
                buyer_phone=order_data.get("buyer_phone"),
                buyer_email=order_data.get("buyer_email"),
                product_sku=order_data["product_sku"],
                product_name=order_data.get("product_name"),
                amount=order_data.get("amount"),
                raw_data=order_data.get("raw"),
                status=OrderStatus.PENDING.value,
            )
            self.db.add(order)
            await self.db.flush()
            await self.db.refresh(order)

        # 更新可能变化的字段
        order.buyer_message = order_data.get("buyer_message", "")
        if order_data.get("buyer_open_uid"):
            order.buyer_open_uid = order_data["buyer_open_uid"]
        if order_data.get("buyer_phone"):
            order.buyer_phone = order_data["buyer_phone"]
        if order_data.get("buyer_email"):
            order.buyer_email = order_data["buyer_email"]
        if order_data.get("raw"):
            order.raw_data = order_data["raw"]

        return order

    async def process_paid_order(self, order: Order) -> dict[str, Any]:
        """处理已付款订单：创建/续期/升级 License。"""
        if order.status == OrderStatus.COMPLETED.value:
            return {"status": "already_completed", "license_key": order.license_key}

        order.status = OrderStatus.PROCESSING.value
        order.error_message = None
        await self.db.commit()

        try:
            policy = await self._get_policy(order)
            old_license_key = extract_license_key(order.buyer_message or "")

            if old_license_key:
                license_data = await self._handle_with_provided_license(
                    order, old_license_key, policy
                )
            else:
                license_data = await self._handle_without_provided_license(
                    order, policy
                )

            # 更新订单
            order.license_id = license_data["id"]
            order.license_key = license_data["attributes"]["key"]
            order.status = OrderStatus.COMPLETED.value
            order.processed_at = datetime.now(timezone.utc)

            # 记录日志（在同一事务中）
            await self._log_action(
                order.id, "license_issued", True, response_data=license_data
            )
            await self.db.commit()

            # 发送通知（事务提交后发送，失败仅记录日志不回滚订单）
            expiry = license_data["attributes"].get("expiry", "")
            license_info = LicenseInfo(key=order.license_key, expiry=str(expiry))
            try:
                await self.notifier.send_license(order, license_info)
            except Exception as notify_exc:
                logger.warning(
                    "license_notify_failed_after_commit",
                    order_id=order.id,
                    error=str(notify_exc),
                )

            await self.alerting.on_order_success()

            return {"status": "success", "license_key": order.license_key}

        except Exception as exc:
            order.status = OrderStatus.FAILED.value
            order.error_message = str(exc)
            order.retry_count += 1
            await self._log_action(
                order.id, "license_issued", False, error_message=str(exc)
            )
            await self.db.commit()
            await self.alerting.on_order_failed()
            raise OrderProcessingError(str(exc)) from exc

    async def process_refund(self, order: Order) -> dict[str, Any]:
        """处理退款：将 License 有效期改为退款日起 1 个月。"""
        if not order.license_id:
            return {"status": "no_license_to_revoke"}

        if order.status == OrderStatus.REFUNDED.value:
            return {"status": "already_refunded"}

        try:
            grace_period_end = datetime.now(timezone.utc) + timedelta(days=30)
            await self.keygen.update_license_expiry(order.license_id, grace_period_end)

            order.status = OrderStatus.REFUNDED.value
            order.refund_processed_at = datetime.now(timezone.utc)

            await self._log_action(
                order.id,
                "refund_processed",
                True,
                response_data={"grace_period_end": grace_period_end.isoformat()},
            )
            await self.db.commit()

            return {
                "status": "refund_processed",
                "grace_period_end": grace_period_end.isoformat(),
            }

        except Exception as exc:
            order.retry_count += 1
            await self._log_action(
                order.id, "refund_processed", False, error_message=str(exc)
            )
            await self.db.commit()
            await self.alerting.on_order_failed()
            raise OrderProcessingError(str(exc)) from exc

    async def _get_policy(self, order: Order) -> PolicyMapping:
        """获取订单对应策略。"""
        result = await self.db.execute(
            select(PolicyMapping).where(
                PolicyMapping.platform == order.platform,
                PolicyMapping.product_sku == order.product_sku,
            )
        )
        policy = result.scalar_one_or_none()
        if not policy:
            raise OrderProcessingError(
                f"Policy not found for platform={order.platform}, "
                f"sku={order.product_sku}"
            )
        return policy

    async def _handle_with_provided_license(
        self, order: Order, old_license_key: str, policy: PolicyMapping
    ) -> dict[str, Any]:
        """用户提供了旧 License Key 时的处理逻辑。"""
        old_license = await self.keygen.validate_license(old_license_key)
        if not old_license:
            raise OrderProcessingError("提供的旧 License Key 无效")

        old_sku = (
            old_license.get("attributes", {}).get("metadata", {}).get("product_sku")
        )

        if old_sku == order.product_sku:
            order.old_license_key = old_license_key
            return await self.keygen.extend_license(old_license["id"], policy.duration)

        await self.keygen.suspend_license(
            old_license["id"], reason=f"upgraded_to_order_{order.order_id}"
        )
        order.old_license_key = old_license_key
        await self._log_action(
            order.id,
            "license_revoked",
            True,
            request_data={"old_license_id": old_license["id"]},
        )
        return await self.keygen.create_license(
            policy.policy_id, order, policy.max_machines, policy.duration
        )

    async def _handle_without_provided_license(
        self, order: Order, policy: PolicyMapping
    ) -> dict[str, Any]:
        """用户未提供旧 License Key 时的处理逻辑。"""
        old_order = await self._find_historical_order(order)
        if old_order and old_order.license_id:
            return await self.keygen.extend_license(
                old_order.license_id, policy.duration
            )

        return await self.keygen.create_license(
            policy.policy_id, order, policy.max_machines, policy.duration
        )

    async def _find_historical_order(self, order: Order) -> Optional[Order]:
        """查找同一买家的历史已完成订单（用于自动续期）。

        匹配策略（强标识符任一匹配即可，避免错发）：
        - 优先使用强标识符：buyer_open_uid > buyer_email > buyer_phone
        - 强标识符任一匹配即可（同平台+同SKU）
        - 若所有强标识符均不存在，才使用 buyer_nick 匹配
        """
        base_where = [
            Order.platform == order.platform,
            Order.product_sku == order.product_sku,
            Order.status == OrderStatus.COMPLETED.value,
            Order.license_id.isnot(None),
        ]
        if order.id:
            base_where.append(Order.id != order.id)

        strong_conditions = []
        if order.buyer_open_uid:
            strong_conditions.append(Order.buyer_open_uid == order.buyer_open_uid)
        if order.buyer_email:
            strong_conditions.append(Order.buyer_email == order.buyer_email)
        if order.buyer_phone:
            strong_conditions.append(Order.buyer_phone == order.buyer_phone)

        if strong_conditions:
            query = select(Order).where(*base_where, or_(*strong_conditions))
            query = query.order_by(Order.created_at.desc())
            result = await self.db.execute(query)
            return result.scalar_one_or_none()

        if order.buyer_nick:
            query = select(Order).where(
                *base_where, Order.buyer_nick == order.buyer_nick
            )
            query = query.order_by(Order.created_at.desc())
            result = await self.db.execute(query)
            return result.scalar_one_or_none()

        return None

    async def _log_action(
        self,
        order_id: int,
        action: str,
        success: bool,
        request_data: Optional[dict] = None,
        response_data: Optional[dict] = None,
        error_message: Optional[str] = None,
    ) -> None:
        """记录操作日志（不自动commit，由调用方控制事务）。"""
        log = OperationLog(
            order_id=order_id,
            action=action,
            status="success" if success else "failed",
            request_data=request_data,
            response_data=response_data,
            error_message=error_message,
        )
        self.db.add(log)
