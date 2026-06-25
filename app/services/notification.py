"""授权码通知服务。"""

from dataclasses import dataclass
from typing import Optional

from app.config import Settings, get_settings
from app.models import Order
from app.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class LicenseInfo:
    """授权码信息。"""

    key: str
    expiry: str


class NotificationService:
    """通知服务：优先站内信，失败后尝试短信/邮件。"""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()

    async def send_license(self, order: Order, license_info: LicenseInfo) -> bool:
        """发送授权码通知，默认只发送一次。"""
        message = self._build_message(license_info)

        # 1. 优先站内信
        if order.platform == "taobao":
            sent = await self._send_taobao_message(order, message)
        elif order.platform == "pinduoduo":
            sent = await self._send_pinduoduo_message(order, message)
        else:
            sent = False

        if sent:
            logger.info(
                "license_sent",
                channel="in_site",
                order_id=order.id,
                platform=order.platform,
            )
            return True

        # 2. 站内信失败则尝试短信
        if order.buyer_phone:
            sent = await self._send_sms(order, message)
            if sent:
                logger.info(
                    "license_sent",
                    channel="sms",
                    order_id=order.id,
                    phone=order.buyer_phone,
                )
                return True

        # 3. 最后尝试邮件
        if order.buyer_email:
            sent = await self._send_email(order, message)
            if sent:
                logger.info(
                    "license_sent",
                    channel="email",
                    order_id=order.id,
                    email=order.buyer_email,
                )
                return True

        logger.warning(
            "license_send_failed", order_id=order.id, platform=order.platform
        )
        return False

    @staticmethod
    def _build_message(license_info: LicenseInfo) -> str:
        return (
            f"感谢购买！\n\n"
            f"您的授权码：{license_info.key}\n"
            f"有效期至：{license_info.expiry}\n\n"
            f"使用方法：\n"
            f"1. 下载安装 APP\n"
            f"2. 打开 APP → 设置 → 输入授权码\n"
            f"3. 享受完整功能！\n\n"
            f"如有问题请联系客服。"
        )

    async def _send_taobao_message(self, order: Order, message: str) -> bool:
        """发送淘宝站内信。"""
        if not self.settings.taobao_app_key or not order.buyer_nick:
            return False
        # 此处调用淘宝开放平台消息 API，实际接入时实现
        logger.warning("taobao_in_site_message_not_implemented", buyer=order.buyer_nick)
        return False

    async def _send_pinduoduo_message(self, order: Order, message: str) -> bool:
        """发送拼多多站内信。"""
        if not self.settings.pinduoduo_client_id or not order.buyer_nick:
            return False
        # 此处调用拼多多开放平台消息 API，实际接入时实现
        logger.warning(
            "pinduoduo_in_site_message_not_implemented", buyer=order.buyer_nick
        )
        return False

    async def _send_sms(self, order: Order, message: str) -> bool:
        """发送短信（阿里云）。"""
        if not all(
            [
                self.settings.aliyun_access_key_id,
                self.settings.aliyun_access_key_secret,
                self.settings.aliyun_sms_sign_name,
                self.settings.aliyun_sms_template_code,
            ]
        ):
            return False
        # 此处调用阿里云短信 API，实际接入时实现
        logger.warning("aliyun_sms_not_implemented", phone=order.buyer_phone)
        return False

    async def _send_email(self, order: Order, message: str) -> bool:
        """发送邮件。"""
        if not all(
            [
                self.settings.smtp_host,
                self.settings.smtp_user,
                self.settings.smtp_pass,
                self.settings.smtp_from,
            ]
        ):
            return False
        # 此处调用 SMTP 发送，实际接入时实现
        logger.warning("smtp_email_not_implemented", email=order.buyer_email)
        return False
