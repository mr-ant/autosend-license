"""拼多多开放平台 API 客户端测试。"""

import pytest

from app.config import Settings
from app.services.pinduoduo_api import PinduoduoAPIClient, _pdd_sign, _pdd_webhook_sign


@pytest.fixture
def pdd_settings():
    return Settings(
        keygen_api_url="https://api.update.ttmeow.com",
        keygen_account_id="test_account",
        keygen_token="test",
        keygen_product_id="test",
        database_url="sqlite+aiosqlite:///:memory:",
        sku_pro_1y="sku_pro_1year",
        sku_enterprise_1y="sku_enterprise_1year",
        admin_jwt_secret="test",
        pinduoduo_client_id="pdd_id",
        pinduoduo_client_secret="pdd_secret",
        pinduoduo_access_token="access_token_123",
    )


class TestPddSign:
    """拼多多签名算法测试。"""

    def test_pdd_api_sign(self):
        """拼多多 API 签名应为 lowercase hex。"""
        params = {"type": "pdd.order.information.get", "order_sn": "123"}
        sign = _pdd_sign(params, "secret")
        assert sign.islower()
        assert len(sign) == 64

    def test_pdd_webhook_sign(self):
        """拼多多 Webhook 签名应为 lowercase hex。"""
        payload = {"order_sn": "123", "order_status": 1}
        sign = _pdd_webhook_sign(payload, "callback_secret")
        assert sign.islower()
        assert len(sign) == 64


class TestPinduoduoAPIClient:
    """PinduoduoAPIClient 测试。"""

    @pytest.mark.asyncio
    async def test_get_order_info(self, httpx_mock, pdd_settings):
        """查询订单详情。"""
        httpx_mock.add_response(
            url="https://open-api.pinduoduo.com/api/router",
            json={
                "order_information_get_response": {
                    "order_info": {"order_sn": "123", "user_id": "USER_123"}
                }
            },
        )

        client = PinduoduoAPIClient(pdd_settings)
        data = await client.get_order_info("123")

        order = data["order_information_get_response"]["order_info"]
        assert order["order_sn"] == "123"
        assert order["user_id"] == "USER_123"

    @pytest.mark.asyncio
    async def test_get_buyer_user_id(self, httpx_mock, pdd_settings):
        """通过订单获取买家 user_id。"""
        httpx_mock.add_response(
            url="https://open-api.pinduoduo.com/api/router",
            json={
                "order_information_get_response": {
                    "order_info": {"order_sn": "123", "user_id": "USER_123"}
                }
            },
        )

        client = PinduoduoAPIClient(pdd_settings)
        result = await client.get_buyer_user_id("123")

        assert result == "USER_123"

    @pytest.mark.asyncio
    async def test_send_service_message(self, httpx_mock, pdd_settings):
        """发送客服消息。"""
        httpx_mock.add_response(
            url="https://open-api.pinduoduo.com/api/router",
            json={"service_message_push_response": {"is_success": True}},
        )

        client = PinduoduoAPIClient(pdd_settings)
        result = await client.send_service_message("USER_123", "hello", order_sn="123")

        assert result is True

    @pytest.mark.asyncio
    async def test_api_error(self, httpx_mock, pdd_settings):
        """拼多多 API 返回错误时抛出异常。"""
        httpx_mock.add_response(
            url="https://open-api.pinduoduo.com/api/router",
            json={
                "error_response": {
                    "error_code": "10001",
                    "error_msg": "参数错误",
                    "sub_msg": "order_sn 不能为空",
                }
            },
        )

        client = PinduoduoAPIClient(pdd_settings)
        from app.services.pinduoduo_api import PinduoduoAPIError

        with pytest.raises(PinduoduoAPIError):
            await client.get_order_info("123")
