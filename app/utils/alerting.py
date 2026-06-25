"""告警服务。"""

import base64
import hashlib
import hmac
import smtplib
import time
import uuid
from datetime import datetime, timezone
from email.mime.text import MIMEText
from enum import Enum
from typing import Optional
from urllib.parse import quote, urlencode

import httpx

from app.config import Settings, get_settings
from app.utils.logger import get_logger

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

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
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
        if not all([smtp_host, smtp_user, smtp_pass, smtp_from]):
            logger.warning("alert_email_not_configured")
            return False

        assert smtp_host and smtp_user and smtp_pass and smtp_from

        try:
            email_msg = MIMEText(message, "plain", "utf-8")
            email_msg["From"] = smtp_from
            email_msg["To"] = smtp_from  # 发送给管理员
            email_msg["Subject"] = f"[自动发码系统] {title}"

            with smtplib.SMTP(smtp_host, self.settings.smtp_port) as server:
                server.starttls()
                server.login(smtp_user, smtp_pass)
                server.send_message(email_msg)

            logger.info("alert_email_sent", title=title)
            return True
        except Exception as exc:
            logger.error("alert_email_failed", error=str(exc))
            return False

    async def _send_alert_sms(self, message: str) -> bool:
        """发送短信告警。"""
        if not all(
            [
                self.settings.aliyun_access_key_id,
                self.settings.aliyun_access_key_secret,
                self.settings.aliyun_sms_sign_name,
                self.settings.aliyun_sms_template_code,
            ]
        ):
            logger.warning("alert_sms_not_configured")
            return False

        try:
            # TODO: 从配置读取管理员手机号
            admin_phone = "管理员手机号"
            params = {
                "SignatureMethod": "HMAC-SHA256",
                "SignatureVersion": "1.0",
                "Format": "JSON",
                "AccessKeyId": self.settings.aliyun_access_key_id,
                "Timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "SignatureNonce": str(uuid.uuid4()),
                "Action": "SendSms",
                "Version": "2017-05-25",
                "PhoneNumbers": admin_phone,
                "SignName": self.settings.aliyun_sms_sign_name,
                "TemplateCode": self.settings.aliyun_sms_template_code,
                "TemplateParam": '{"message":"' + message[:20] + '"}',
            }

            sorted_params = sorted(params.items())
            canonical = urlencode(sorted_params)
            sign_string = f"GET&%2F&{quote(canonical, safe='')}"
            signature = base64.b64encode(
                hmac.new(
                    f"{self.settings.aliyun_access_key_secret}&".encode(),
                    sign_string.encode(),
                    hashlib.sha256,
                ).digest()
            ).decode()

            async with httpx.AsyncClient() as client:
                response = await client.get(
                    "https://dysmsapi.aliyuncs.com/",
                    params={**params, "Signature": signature},
                )
                result = response.json()
                if result.get("Code") == "OK":
                    logger.info("alert_sms_sent")
                    return True
                logger.warning("alert_sms_rejected", response=result)
                return False
        except Exception as exc:
            logger.error("alert_sms_failed", error=str(exc))
            return False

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
