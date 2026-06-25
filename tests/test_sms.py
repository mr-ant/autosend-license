"""阿里云短信客户端测试。"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.config import Settings
from app.utils.sms import SmsClient


@pytest.fixture
def sms_settings():
    return Settings(
        keygen_api_url="https://api.update.ttmeow.com",
        keygen_account_id="test_account",
        keygen_token="test",
        keygen_product_id="test",
        database_url="sqlite+aiosqlite:///:memory:",
        sku_pro_1y="sku_pro_1year",
        sku_enterprise_1y="sku_enterprise_1year",
        admin_jwt_secret="test",
        aliyun_access_key_id="aliyun_id",
        aliyun_access_key_secret="aliyun_secret",
        aliyun_sms_sign_name="签名",
        aliyun_sms_template_code="SMS_123",
    )


class TestSmsClient:
    """SmsClient 测试。"""

    @pytest.mark.asyncio
    async def test_send_sms_success(self, sms_settings):
        """短信发送成功返回 True。"""
        client = SmsClient(sms_settings)

        mock_response = MagicMock()
        mock_response.body = MagicMock()
        mock_response.body.code = "OK"

        mock_dysms_client = AsyncMock()
        mock_dysms_client.send_sms_async = AsyncMock(return_value=mock_response)

        with patch("app.utils.sms.DysmsapiClient", return_value=mock_dysms_client):
            result = await client.send(
                phone_numbers="13800138000",
                template_param={"code": "1234"},
            )

        assert result is True

    @pytest.mark.asyncio
    async def test_send_sms_failure(self, sms_settings):
        """短信发送失败返回 False。"""
        client = SmsClient(sms_settings)

        mock_response = MagicMock()
        mock_response.body = MagicMock()
        mock_response.body.code = "isv.BUSINESS_LIMIT_CONTROL"
        mock_response.body.message = "频率限制"

        mock_dysms_client = AsyncMock()
        mock_dysms_client.send_sms_async = AsyncMock(return_value=mock_response)

        with patch("app.utils.sms.DysmsapiClient", return_value=mock_dysms_client):
            result = await client.send(
                phone_numbers="13800138000",
                template_param={"code": "1234"},
            )

        assert result is False

    @pytest.mark.asyncio
    async def test_send_sms_not_configured(self):
        """未配置短信参数返回 False。"""
        settings = Settings(
            keygen_api_url="https://api.update.ttmeow.com",
            keygen_token="test",
            keygen_product_id="test",
            database_url="sqlite+aiosqlite:///:memory:",
            sku_pro_1y="sku_pro_1year",
            sku_enterprise_1y="sku_enterprise_1year",
            admin_jwt_secret="test",
        )
        client = SmsClient(settings)
        result = await client.send(
            phone_numbers="13800138000",
            template_param={"code": "1234"},
        )

        assert result is False
