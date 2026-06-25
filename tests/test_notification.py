"""通知服务测试。"""

from unittest.mock import AsyncMock, patch

import pytest

from app.config import Settings
from app.models import Order
from app.services.notification import LicenseInfo, NotificationService


class TestNotificationService:
    """通知服务测试。"""

    @pytest.fixture
    def settings(self):
        return Settings(
            keygen_api_url="https://api.update.ttmeow.com",
            keygen_account_id="test_account",
            keygen_token="test",
            keygen_product_id="test",
            database_url="sqlite+aiosqlite:///:memory:",
            sku_pro_1y="sku_pro_1year",
            sku_enterprise_1y="sku_enterprise_1year",
            admin_jwt_secret="test",
            # 淘宝配置
            taobao_app_key="taobao_key",
            taobao_app_secret="taobao_secret",
            # 拼多多配置
            pinduoduo_client_id="pdd_id",
            pinduoduo_client_secret="pdd_secret",
            # 阿里云短信
            aliyun_access_key_id="aliyun_id",
            aliyun_access_key_secret="aliyun_secret",
            aliyun_sms_sign_name="签名",
            aliyun_sms_template_code="SMS_123",
            # SMTP
            smtp_host="smtp.example.com",
            smtp_user="user",
            smtp_pass="pass",
            smtp_from="noreply@example.com",
        )

    @pytest.fixture
    def taobao_order(self):
        order = Order(
            id=1,
            platform="taobao",
            order_id="T001",
            buyer_nick="buyer1",
            buyer_phone="13800138000",
            buyer_email="buyer@example.com",
            product_sku="sku_pro_1year",
        )
        return order

    @pytest.fixture
    def license_info(self):
        return LicenseInfo(key="ABCD-1234-EFGH-5678", expiry="2027-06-25T00:00:00Z")

    @pytest.mark.asyncio
    async def test_send_taobao_in_site_message_succeeds(
        self, settings, taobao_order, license_info
    ):
        """站内信发送成功时返回 True。"""
        service = NotificationService(settings)
        with patch.object(
            service, "_send_taobao_message", new_callable=AsyncMock
        ) as mock_send:
            mock_send.return_value = True
            result = await service.send_license(taobao_order, license_info)
            assert result is True
            mock_send.assert_called_once()

    @pytest.mark.asyncio
    async def test_fallback_to_sms_when_in_site_fails(
        self, settings, taobao_order, license_info
    ):
        """站内信失败时回退到短信。"""
        service = NotificationService(settings)
        with patch.object(
            service, "_send_taobao_message", new_callable=AsyncMock
        ) as mock_in_site:
            mock_in_site.return_value = False
            with patch.object(service, "_send_sms", new_callable=AsyncMock) as mock_sms:
                mock_sms.return_value = True
                result = await service.send_license(taobao_order, license_info)
                assert result is True
                mock_sms.assert_called_once()

    @pytest.mark.asyncio
    async def test_fallback_to_email_when_sms_fails(
        self, settings, taobao_order, license_info
    ):
        """站内信和短信都失败时回退到邮件。"""
        service = NotificationService(settings)
        with patch.object(
            service, "_send_taobao_message", new_callable=AsyncMock
        ) as mock_in_site:
            mock_in_site.return_value = False
            with patch.object(service, "_send_sms", new_callable=AsyncMock) as mock_sms:
                mock_sms.return_value = False
                with patch.object(
                    service, "_send_email", new_callable=AsyncMock
                ) as mock_email:
                    mock_email.return_value = True
                    result = await service.send_license(taobao_order, license_info)
                    assert result is True
                    mock_email.assert_called_once()

    @pytest.mark.asyncio
    async def test_all_channels_fail_returns_false(
        self, settings, taobao_order, license_info
    ):
        """所有渠道都失败时返回 False。"""
        service = NotificationService(settings)
        with patch.object(
            service, "_send_taobao_message", new_callable=AsyncMock
        ) as mock_in_site:
            mock_in_site.return_value = False
            with patch.object(service, "_send_sms", new_callable=AsyncMock) as mock_sms:
                mock_sms.return_value = False
                with patch.object(
                    service, "_send_email", new_callable=AsyncMock
                ) as mock_email:
                    mock_email.return_value = False
                    result = await service.send_license(taobao_order, license_info)
                    assert result is False
