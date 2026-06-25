"""平台订单状态查询服务测试。"""

from unittest.mock import AsyncMock

import pytest

from app.config import Settings
from app.services.platform import PlatformQueryService, PlatformStatus


@pytest.fixture
def platform_settings():
    return Settings(
        keygen_api_url="https://api.update.ttmeow.com",
        keygen_account_id="test_account",
        keygen_token="test",
        keygen_product_id="test",
        database_url="sqlite+aiosqlite:///:memory:",
        sku_pro_1y="sku_pro_1year",
        sku_enterprise_1y="sku_enterprise_1year",
        admin_jwt_secret="test",
        taobao_app_key="taobao_key",
        taobao_app_secret="taobao_secret",
        pinduoduo_client_id="pdd_id",
        pinduoduo_client_secret="pdd_secret",
    )


class TestPlatformQueryService:
    """PlatformQueryService 测试。"""

    @pytest.mark.asyncio
    async def test_taobao_paid_status(self, platform_settings):
        """淘宝已付款订单返回 PAID。"""
        taobao_client = AsyncMock()
        taobao_client.get_trade_fullinfo.return_value = {
            "trade_fullinfo_get_response": {
                "trade": {"status": "TRADE_SUCCESS", "refund_status": ""}
            }
        }

        service = PlatformQueryService(platform_settings, taobao_client=taobao_client)
        result = await service.query_order_status("taobao", "T001")

        assert result == PlatformStatus.PAID

    @pytest.mark.asyncio
    async def test_taobao_refunded_status(self, platform_settings):
        """淘宝退款成功返回 REFUNDED。"""
        taobao_client = AsyncMock()
        taobao_client.get_trade_fullinfo.return_value = {
            "trade_fullinfo_get_response": {
                "trade": {"status": "TRADE_CLOSED", "refund_status": "SUCCESS"}
            }
        }

        service = PlatformQueryService(platform_settings, taobao_client=taobao_client)
        result = await service.query_order_status("taobao", "T001")

        assert result == PlatformStatus.REFUNDED

    @pytest.mark.asyncio
    async def test_taobao_api_error_returns_unknown(self, platform_settings):
        """淘宝 API 异常返回 UNKNOWN。"""
        taobao_client = AsyncMock()
        from app.services.taobao_api import TaobaoAPIError

        taobao_client.get_trade_fullinfo.side_effect = TaobaoAPIError("API error")

        service = PlatformQueryService(platform_settings, taobao_client=taobao_client)
        result = await service.query_order_status("taobao", "T001")

        assert result == PlatformStatus.UNKNOWN

    @pytest.mark.asyncio
    async def test_pinduoduo_paid_status(self, platform_settings):
        """拼多多已付款订单返回 PAID。"""
        pdd_client = AsyncMock()
        pdd_client.get_order_info.return_value = {
            "order_information_get_response": {
                "order_info": {"order_status": 1, "refund_status": 0}
            }
        }

        service = PlatformQueryService(platform_settings, pinduoduo_client=pdd_client)
        result = await service.query_order_status("pinduoduo", "P001")

        assert result == PlatformStatus.PAID

    @pytest.mark.asyncio
    async def test_pinduoduo_refunded_status(self, platform_settings):
        """拼多多退款成功返回 REFUNDED。"""
        pdd_client = AsyncMock()
        pdd_client.get_order_info.return_value = {
            "order_information_get_response": {
                "order_info": {"order_status": 5, "refund_status": 2}
            }
        }

        service = PlatformQueryService(platform_settings, pinduoduo_client=pdd_client)
        result = await service.query_order_status("pinduoduo", "P001")

        assert result == PlatformStatus.REFUNDED

    @pytest.mark.asyncio
    async def test_pinduoduo_api_error_returns_unknown(self, platform_settings):
        """拼多多 API 异常返回 UNKNOWN。"""
        pdd_client = AsyncMock()
        from app.services.pinduoduo_api import PinduoduoAPIError

        pdd_client.get_order_info.side_effect = PinduoduoAPIError("API error")

        service = PlatformQueryService(platform_settings, pinduoduo_client=pdd_client)
        result = await service.query_order_status("pinduoduo", "P001")

        assert result == PlatformStatus.UNKNOWN

    @pytest.mark.asyncio
    async def test_unknown_platform(self, platform_settings):
        """未知平台返回 UNKNOWN。"""
        service = PlatformQueryService(platform_settings)
        result = await service.query_order_status("unknown", "X001")

        assert result == PlatformStatus.UNKNOWN
