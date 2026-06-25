"""告警服务测试。"""

from unittest.mock import AsyncMock, patch

import pytest

from app.config import Settings
from app.utils.alerting import AlertLevel, AlertService


class TestAlertService:
    """告警服务测试。"""

    @pytest.fixture
    def alert_service(self):
        settings = Settings(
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
            smtp_host="smtp.example.com",
            smtp_user="user",
            smtp_pass="pass",
            smtp_from="alerts@example.com",
            alert_email_recipients="ops@example.com",
            alert_sms_recipients="13800138000",
        )
        return AlertService(settings)

    @pytest.mark.asyncio
    async def test_alert_sends_email(self, alert_service):
        """告警应发送邮件。"""
        with patch.object(
            alert_service, "_send_alert_email", new_callable=AsyncMock
        ) as mock:
            mock.return_value = True
            await alert_service.send_alert(
                level=AlertLevel.HIGH,
                title="连续订单失败",
                message="5 个订单连续失败",
            )
            mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_alert_sends_sms_for_critical(self, alert_service):
        """关键告警应发送短信。"""
        with patch.object(
            alert_service, "_send_alert_sms", new_callable=AsyncMock
        ) as mock:
            mock.return_value = True
            await alert_service.send_alert(
                level=AlertLevel.CRITICAL,
                title="Keygen API 不可用",
                message="连续 5 个订单失败",
            )
            mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_consecutive_failures_trigger_alert(self, alert_service):
        """连续失败达到阈值触发告警。"""
        with patch.object(
            alert_service, "send_alert", new_callable=AsyncMock
        ) as mock_alert:
            for _ in range(AlertService.CONSECUTIVE_FAILURES_THRESHOLD):
                await alert_service.on_order_failed()
            mock_alert.assert_called_once()
