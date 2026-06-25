"""淘宝 TOP API 客户端测试。"""

import pytest

from app.config import Settings
from app.services.taobao_api import TaobaoAPIClient, _top_sign


@pytest.fixture
def taobao_settings():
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
        taobao_access_token="access_token_123",
    )


class TestTopSign:
    """TOP 签名算法测试。"""

    def test_md5_signature(self):
        """MD5 签名应符合 TOP 规则。"""
        params = {"method": "taobao.trade.fullinfo.get", "tid": "123"}
        sign = _top_sign(params, "secret", sign_method="md5")
        assert sign.isupper()
        assert len(sign) == 32

    def test_hmac_md5_signature(self):
        """HMAC-MD5 签名应符合 TOP 规则。"""
        params = {"method": "taobao.trade.fullinfo.get", "tid": "123"}
        sign = _top_sign(params, "secret", sign_method="hmac-md5")
        assert sign.isupper()
        assert len(sign) == 32


class TestTaobaoAPIClient:
    """TaobaoAPIClient 测试。"""

    @pytest.mark.asyncio
    async def test_get_trade_fullinfo(self, httpx_mock, taobao_settings):
        """查询订单详情。"""
        httpx_mock.add_response(
            url="https://eco.taobao.com/router/rest",
            json={
                "trade_fullinfo_get_response": {
                    "trade": {
                        "tid": "123",
                        "status": "TRADE_SUCCESS",
                        "buyer_open_uid": "OPEN_UID_123",
                    }
                }
            },
        )

        client = TaobaoAPIClient(taobao_settings)
        data = await client.get_trade_fullinfo("123")

        trade = data["trade_fullinfo_get_response"]["trade"]
        assert trade["tid"] == "123"
        assert trade["buyer_open_uid"] == "OPEN_UID_123"

    @pytest.mark.asyncio
    async def test_send_customer_message(self, httpx_mock, taobao_settings):
        """发送客服消息。"""
        httpx_mock.add_response(
            url="https://eco.taobao.com/router/rest",
            json={"openim_custmsg_push_response": {"result": {"success": True}}},
        )

        client = TaobaoAPIClient(taobao_settings)
        result = await client.send_customer_message("OPEN_UID_123", "hello")

        assert result is True

    @pytest.mark.asyncio
    async def test_send_customer_message_failure(self, httpx_mock, taobao_settings):
        """发送客服消息失败。"""
        httpx_mock.add_response(
            url="https://eco.taobao.com/router/rest",
            json={"openim_custmsg_push_response": {"result": {"success": False}}},
        )

        client = TaobaoAPIClient(taobao_settings)
        result = await client.send_customer_message("OPEN_UID_123", "hello")

        assert result is False

    @pytest.mark.asyncio
    async def test_get_buyer_open_uid(self, httpx_mock, taobao_settings):
        """通过订单获取买家 open_uid。"""
        httpx_mock.add_response(
            url="https://eco.taobao.com/router/rest",
            json={
                "trade_fullinfo_get_response": {
                    "trade": {"tid": "123", "buyer_open_uid": "OPEN_UID_123"}
                }
            },
        )

        client = TaobaoAPIClient(taobao_settings)
        result = await client.get_buyer_open_uid("123")

        assert result == "OPEN_UID_123"

    @pytest.mark.asyncio
    async def test_api_error(self, httpx_mock, taobao_settings):
        """TOP API 返回错误时抛出异常。"""
        httpx_mock.add_response(
            url="https://eco.taobao.com/router/rest",
            json={
                "error_response": {
                    "code": 40,
                    "msg": "Invalid arguments",
                    "sub_msg": "missing tid",
                }
            },
        )

        client = TaobaoAPIClient(taobao_settings)
        from app.services.taobao_api import TaobaoAPIError

        with pytest.raises(TaobaoAPIError):
            await client.get_trade_fullinfo("123")
