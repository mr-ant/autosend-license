"""订单处理核心逻辑测试。"""

from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

from app.models import Order, OrderStatus, PolicyMapping
from app.services.keygen import ONE_YEAR_SECONDS
from app.services.order import OrderProcessingError, OrderService


@pytest.fixture
def paid_order_data():
    return {
        "platform": "taobao",
        "order_id": "T001",
        "buyer_nick": "user1",
        "buyer_phone": "138******00",
        "buyer_email": "u***@***********",
        "product_sku": "sku_pro_1year",
        "product_name": "专业版-1年",
        "amount": 29.90,
    }


@pytest_asyncio.fixture
async def policy_mapping(db):
    mapping = PolicyMapping(
        platform="taobao",
        product_sku="sku_pro_1year",
        policy_id="policy_123",
        policy_name="专业版1年",
        duration=365 * 24 * 60 * 60,
        max_machines=2,
    )
    db.add(mapping)
    await db.commit()
    return mapping


@pytest_asyncio.fixture
async def enterprise_policy(db):
    mapping = PolicyMapping(
        platform="taobao",
        product_sku="sku_enterprise_1year",
        policy_id="policy_enterprise",
        policy_name="机构版1年",
        duration=365 * 24 * 60 * 60,
        max_machines=10,
    )
    db.add(mapping)
    await db.commit()
    return mapping


class TestOrderServiceProcessPaidOrder:
    """订单付款处理测试。"""

    @pytest.mark.asyncio
    async def test_create_new_license(
        self, db, settings, paid_order_data, policy_mapping
    ):
        """新订单应创建 License。"""
        keygen_mock = AsyncMock()
        keygen_mock.create_license.return_value = {
            "id": "lic_new",
            "attributes": {
                "key": "ABCD-1234-EFGH-5678",
                "expiry": "2027-06-25T00:00:00Z",
            },
        }
        notifier_mock = AsyncMock()
        notifier_mock.send_license.return_value = True

        service = OrderService(
            db, settings=settings, keygen=keygen_mock, notifier=notifier_mock
        )
        order = await service.get_or_create_order(paid_order_data)
        result = await service.process_paid_order(order)

        assert result["status"] == "success"
        assert result["license_key"] == "ABCD-1234-EFGH-5678"
        assert order.status == OrderStatus.COMPLETED.value
        keygen_mock.create_license.assert_called_once()
        notifier_mock.send_license.assert_called_once()

    @pytest.mark.asyncio
    async def test_extend_same_sku_with_provided_license(
        self, db, settings, paid_order_data, policy_mapping
    ):
        """提供同 SKU 旧 License 时续期。"""
        paid_order_data["buyer_message"] = "续期：ABCD-1234-EFGH-5678"

        keygen_mock = AsyncMock()
        keygen_mock.validate_license.return_value = {
            "id": "lic_old",
            "attributes": {
                "metadata": {"product_sku": "sku_pro_1year"},
                "key": "ABCD-1234-EFGH-5678",
            },
        }
        keygen_mock.extend_license.return_value = {
            "id": "lic_old",
            "attributes": {
                "key": "ABCD-1234-EFGH-5678",
                "expiry": "2028-06-25T00:00:00Z",
            },
        }
        notifier_mock = AsyncMock()
        notifier_mock.send_license.return_value = True

        service = OrderService(
            db, settings=settings, keygen=keygen_mock, notifier=notifier_mock
        )
        order = await service.get_or_create_order(paid_order_data)
        result = await service.process_paid_order(order)

        assert result["license_key"] == "ABCD-1234-EFGH-5678"
        keygen_mock.extend_license.assert_called_once_with("lic_old", ONE_YEAR_SECONDS)
        keygen_mock.create_license.assert_not_called()

    @pytest.mark.asyncio
    async def test_upgrade_different_sku(
        self, db, settings, paid_order_data, enterprise_policy
    ):
        """提供不同 SKU 旧 License 时升级/降级：吊销旧 License，创建新 License。"""
        paid_order_data["product_sku"] = "sku_enterprise_1year"
        paid_order_data["buyer_message"] = "升级：ABCD-1234-EFGH-5678"

        keygen_mock = AsyncMock()
        keygen_mock.validate_license.return_value = {
            "id": "lic_old",
            "attributes": {
                "metadata": {"product_sku": "sku_pro_1year"},
                "key": "ABCD-1234-EFGH-5678",
            },
        }
        keygen_mock.suspend_license.return_value = {"id": "lic_old"}
        keygen_mock.create_license.return_value = {
            "id": "lic_new",
            "attributes": {
                "key": "EFGH-5678-ABCD-1234",
                "expiry": "2027-06-25T00:00:00Z",
            },
        }
        notifier_mock = AsyncMock()
        notifier_mock.send_license.return_value = True

        service = OrderService(
            db, settings=settings, keygen=keygen_mock, notifier=notifier_mock
        )
        order = await service.get_or_create_order(paid_order_data)
        result = await service.process_paid_order(order)

        assert result["license_key"] == "EFGH-5678-ABCD-1234"
        keygen_mock.suspend_license.assert_called_once()
        keygen_mock.create_license.assert_called_once()
        keygen_mock.delete_license.assert_not_called()

    @pytest.mark.asyncio
    async def test_extend_via_historical_order(
        self, db, settings, paid_order_data, policy_mapping
    ):
        """未提供 License Key 但历史订单匹配时续期。"""
        old_order = Order(
            platform="taobao",
            order_id="OLD001",
            buyer_nick="user1",
            buyer_email="u***@***********",
            buyer_phone="138******00",
            product_sku="sku_pro_1year",
            status=OrderStatus.COMPLETED.value,
            license_id="lic_historical",
            license_key="HIST-ORIC-ALKE-Y123",
            processed_at=datetime.now(timezone.utc),
        )
        db.add(old_order)
        await db.commit()

        keygen_mock = AsyncMock()
        keygen_mock.extend_license.return_value = {
            "id": "lic_historical",
            "attributes": {
                "key": "HIST-ORIC-ALKE-Y123",
                "expiry": "2028-06-25T00:00:00Z",
            },
        }
        notifier_mock = AsyncMock()
        notifier_mock.send_license.return_value = True

        service = OrderService(
            db, settings=settings, keygen=keygen_mock, notifier=notifier_mock
        )
        order = await service.get_or_create_order(paid_order_data)
        result = await service.process_paid_order(order)

        assert result["license_key"] == "HIST-ORIC-ALKE-Y123"
        keygen_mock.extend_license.assert_called_once_with(
            "lic_historical", ONE_YEAR_SECONDS
        )

    @pytest.mark.asyncio
    async def test_policy_not_found(self, db, settings, paid_order_data):
        """找不到策略时订单失败。"""
        keygen_mock = AsyncMock()
        notifier_mock = AsyncMock()

        service = OrderService(
            db, settings=settings, keygen=keygen_mock, notifier=notifier_mock
        )
        order = await service.get_or_create_order(paid_order_data)

        with pytest.raises(OrderProcessingError):
            await service.process_paid_order(order)

        assert order.status == OrderStatus.FAILED.value


class TestOrderServiceProcessRefund:
    """订单退款处理测试。"""

    @pytest.mark.asyncio
    async def test_refund_updates_license_expiry(self, db, settings):
        """退款将 License 有效期设为退款日起 30 天。"""
        order = Order(
            platform="taobao",
            order_id="T001",
            buyer_nick="user1",
            product_sku="sku_pro_1year",
            status=OrderStatus.COMPLETED.value,
            license_id="lic_123",
            license_key="ABCD-1234-EFGH-5678",
        )
        db.add(order)
        await db.commit()

        keygen_mock = AsyncMock()
        keygen_mock.update_license_expiry.return_value = {
            "id": "lic_123",
            "attributes": {"expiry": "2026-07-25T00:00:00Z"},
        }
        notifier_mock = AsyncMock()

        service = OrderService(
            db, settings=settings, keygen=keygen_mock, notifier=notifier_mock
        )
        result = await service.process_refund(order)

        assert result["status"] == "refund_processed"
        assert order.status == OrderStatus.REFUNDED.value
        keygen_mock.update_license_expiry.assert_called_once()

    @pytest.mark.asyncio
    async def test_refund_without_license(self, db, settings):
        """没有 License 的订单退款直接返回 no_license_to_revoke。"""
        order = Order(
            platform="taobao",
            order_id="T001",
            buyer_nick="user1",
            product_sku="sku_pro_1year",
            status=OrderStatus.COMPLETED.value,
        )
        db.add(order)
        await db.commit()

        keygen_mock = AsyncMock()
        notifier_mock = AsyncMock()

        service = OrderService(
            db, settings=settings, keygen=keygen_mock, notifier=notifier_mock
        )
        result = await service.process_refund(order)

        assert result["status"] == "no_license_to_revoke"
        keygen_mock.update_license_expiry.assert_not_called()

    @pytest.mark.asyncio
    async def test_refund_idempotent(self, db, settings):
        """已退款订单再次退款直接返回 already_refunded。"""
        order = Order(
            platform="taobao",
            order_id="T001",
            buyer_nick="user1",
            product_sku="sku_pro_1year",
            status=OrderStatus.REFUNDED.value,
            license_id="lic_123",
            license_key="ABCD-1234-EFGH-5678",
        )
        db.add(order)
        await db.commit()

        keygen_mock = AsyncMock()
        notifier_mock = AsyncMock()

        service = OrderService(
            db, settings=settings, keygen=keygen_mock, notifier=notifier_mock
        )
        result = await service.process_refund(order)

        assert result["status"] == "already_refunded"
        keygen_mock.update_license_expiry.assert_not_called()
