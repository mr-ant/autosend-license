"""轮询补漏任务测试。"""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models import Order, OrderStatus
from app.services.platform import PlatformStatus
from app.tasks.scheduler import poll_unprocessed_orders


class _DummySession:
    """用于 refunded 测试的简易会话包装。"""

    def __init__(self, session):
        self._session = session

    async def __aenter__(self):
        return self._session

    async def __aexit__(self, exc_type, exc, tb):
        pass


class TestPollUnprocessedOrders:
    """轮询补漏任务测试。"""

    @pytest.mark.asyncio
    async def test_refunded_order_not_retried_as_paid(self, db):
        """已退款的订单不应被当作已付款重试。"""
        order = Order(
            id=1,
            platform="taobao",
            order_id="T001",
            buyer_nick="user1",
            product_sku="sku_pro_1year",
            status=OrderStatus.REFUNDED.value,
        )
        db.add(order)
        await db.commit()

        with patch(
            "app.tasks.scheduler.AsyncSessionLocal", return_value=_DummySession(db)
        ):
            with patch("app.tasks.scheduler.OrderService") as mock_service_class:
                mock_service = MagicMock()
                mock_service_class.return_value = mock_service

                await poll_unprocessed_orders()

                # REFUNDED 状态不在查询范围内，不应被处理
                mock_service.process_paid_order.assert_not_called()
                mock_service.process_refund.assert_not_called()

    @pytest.mark.asyncio
    async def test_pending_order_polled_and_retried(self, db, settings):
        """pending 订单应被轮询并重试。"""
        order = Order(
            id=2,
            platform="taobao",
            order_id="T002",
            buyer_nick="user2",
            product_sku="sku_pro_1year",
            status=OrderStatus.PENDING.value,
            created_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
        )
        db.add(order)
        await db.commit()

        with patch("app.tasks.scheduler.AsyncSessionLocal") as mock_session_local:
            mock_session = AsyncMock()
            mock_session_local.return_value.__aenter__.return_value = mock_session

            # 两次查询：未处理订单 + 已完成订单退款检测
            pending_result = AsyncMock()
            pending_scalars = MagicMock()
            pending_scalars.all.return_value = [order]
            pending_result.scalars = MagicMock(return_value=pending_scalars)

            completed_result = AsyncMock()
            completed_scalars = MagicMock()
            completed_scalars.all.return_value = []
            completed_result.scalars = MagicMock(return_value=completed_scalars)

            mock_session.execute.side_effect = [pending_result, completed_result]

            with patch("app.tasks.scheduler.OrderService") as mock_service_class:
                mock_service = AsyncMock()
                mock_service.process_paid_order = AsyncMock()
                mock_service_class.return_value = mock_service

                with patch(
                    "app.tasks.scheduler.PlatformQueryService"
                ) as mock_platform_class:
                    mock_platform = AsyncMock()
                    mock_platform.query_order_status = AsyncMock(
                        return_value=PlatformStatus.PAID
                    )
                    mock_platform_class.return_value = mock_platform

                    await poll_unprocessed_orders()

                    mock_service.process_paid_order.assert_called_once()

    @pytest.mark.asyncio
    async def test_completed_order_refund_detected(self, db, settings):
        """已完成订单检测到退款时应处理退款。"""
        order = Order(
            id=3,
            platform="taobao",
            order_id="T003",
            buyer_nick="user3",
            product_sku="sku_pro_1year",
            status=OrderStatus.COMPLETED.value,
            license_id="lic_123",
            processed_at=datetime.now(timezone.utc),
        )
        db.add(order)
        await db.commit()

        with patch("app.tasks.scheduler.AsyncSessionLocal") as mock_session_local:
            mock_session = AsyncMock()
            mock_session_local.return_value.__aenter__.return_value = mock_session

            pending_result = AsyncMock()
            pending_scalars = MagicMock()
            pending_scalars.all.return_value = []
            pending_result.scalars = MagicMock(return_value=pending_scalars)

            completed_result = AsyncMock()
            completed_scalars = MagicMock()
            completed_scalars.all.return_value = [order]
            completed_result.scalars = MagicMock(return_value=completed_scalars)

            mock_session.execute.side_effect = [pending_result, completed_result]

            with patch("app.tasks.scheduler.OrderService") as mock_service_class:
                mock_service = AsyncMock()
                mock_service.process_refund = AsyncMock()
                mock_service_class.return_value = mock_service

                with patch(
                    "app.tasks.scheduler.PlatformQueryService"
                ) as mock_platform_class:
                    mock_platform = AsyncMock()
                    mock_platform.query_order_status = AsyncMock(
                        return_value=PlatformStatus.REFUNDED
                    )
                    mock_platform_class.return_value = mock_platform

                    await poll_unprocessed_orders()

                    mock_service.process_refund.assert_called_once()
