"""告警服务。"""

from datetime import datetime, timezone
from email.mime.text import MIMEText
from enum import Enum
from typing import Optional

import aiosmtplib

from app.config import Settings, get_settings
from app.utils.logger import get_logger
from app.utils.sms import SmsClient

logger = get_logger(__name__)


class AlertLevel(str, Enum):
    """告警级别。"""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AlertService:
    """告警服务：支持邮件和短信告警。"""

    # 告警阈值配置
    CONSECUTIVE_FAILURES_THRESHOLD = 5

    def __init__(
        self,
        settings: Optional[Settings] = None,
        sms_client: Optional[SmsClient] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.sms_client = sms_client or SmsClient(self.settings)
        self._failure_count = 0  # 简单内存计数，生产环境用 Redis

    async def send_alert(
        self,
        level: AlertLevel,
        title: str,
        message: str,
        force_sms: bool = False,
    ) -> None:
        """发送告警。"""
        alert_time = datetime.now(timezone.utc).isoformat()
        full_message = f"[{level.value.upper()}] {title}\n{message}\n时间：{alert_time}"

        # 邮件告警
        await self._send_alert_email(title, full_message)

        # 高危告警发送短信
        if level in (AlertLevel.HIGH, AlertLevel.CRITICAL) or force_sms:
            await self._send_alert_sms(full_message)

    async def _send_alert_email(self, title: str, message: str) -> bool:
        """发送邮件告警。"""
        smtp_host = self.settings.smtp_host
        smtp_user = self.settings.smtp_user
        smtp_pass = self.settings.smtp_pass
        smtp_from = self.settings.smtp_from
        recipients = self.settings.alert_email_recipient_list
        if not all([smtp_host, smtp_user, smtp_pass, smtp_from]) or not recipients:
            logger.warning("alert_email_not_configured")
            return False

        assert smtp_host and smtp_user and smtp_pass and smtp_from

        try:
            email_msg = MIMEText(message, "plain", "utf-8")
            email_msg["From"] = smtp_from
            email_msg["To"] = ", ".join(recipients)
            email_msg["Subject"] = f"[自动发码系统] {title}"

            await aiosmtplib.send(
                email_msg,
                hostname=smtp_host,
                port=self.settings.smtp_port,
                username=smtp_user,
                password=smtp_pass,
                start_tls=True,
            )

            logger.info("alert_email_sent", title=title, recipients=recipients)
            return True
        except Exception as exc:
            logger.error("alert_email_failed", error=str(exc))
            return False

    async def _send_alert_sms(self, message: str) -> bool:
        """发送短信告警。"""
        recipients = self.settings.alert_sms_recipient_list
        if not recipients:
            logger.warning("alert_sms_recipients_not_configured")
            return False

        return await self.sms_client.send(
            phone_numbers=",".join(recipients),
            template_param={"message": message[:20]},
        )

    async def on_order_failed(self) -> None:
        """订单失败时调用，达到阈值触发告警。"""
        self._failure_count += 1
        if self._failure_count >= self.CONSECUTIVE_FAILURES_THRESHOLD:
            await self.send_alert(
                level=AlertLevel.CRITICAL,
                title="连续订单失败",
                message=f"连续 {self._failure_count} 个订单处理失败，请检查系统状态。",
                force_sms=True,
            )

    async def on_order_success(self) -> None:
        """订单成功时重置计数器。"""
        self._failure_count = 0
