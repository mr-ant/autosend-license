"""授权码通知服务。"""

from dataclasses import dataclass
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

import aiosmtplib
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.models import Order
from app.services.pinduoduo_api import PinduoduoAPIClient
from app.services.taobao_api import TaobaoAPIClient
from app.utils.logger import get_logger
from app.utils.sms import SmsClient

logger = get_logger(__name__)


@dataclass
class LicenseInfo:
    """授权码信息。"""

    key: str
    expiry: str


class NotificationService:
    """通知服务：优先站内信，失败后尝试短信/邮件。"""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        db: Optional[AsyncSession] = None,
        taobao_client: Optional[TaobaoAPIClient] = None,
        pinduoduo_client: Optional[PinduoduoAPIClient] = None,
        sms_client: Optional[SmsClient] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.taobao_client = taobao_client or TaobaoAPIClient(self.settings, db=db)
        self.pinduoduo_client = pinduoduo_client or PinduoduoAPIClient(
            self.settings, db=db
        )
        self.sms_client = sms_client or SmsClient(self.settings)
        self._smtp: Optional[aiosmtplib.SMTP] = None

    async def _get_smtp(self) -> aiosmtplib.SMTP:
        if self._smtp is None or not self._smtp.is_connected:
            smtp_host = self.settings.smtp_host
            smtp_user = self.settings.smtp_user
            smtp_pass = self.settings.smtp_pass
            if smtp_host is None or smtp_user is None or smtp_pass is None:
                raise RuntimeError("SMTP 配置不完整")

            smtp = aiosmtplib.SMTP(
                hostname=smtp_host,
                port=self.settings.smtp_port,
                start_tls=True,
            )
            await smtp.connect()
            await smtp.login(smtp_user, smtp_pass)
            self._smtp = smtp
        return self._smtp

    async def close(self) -> None:
        if self._smtp is not None:
            try:
                if self._smtp.is_connected:
                    await self._smtp.quit()
            except Exception:
                pass
            self._smtp = None
        await self.taobao_client.close()
        await self.pinduoduo_client.close()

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
            sent = await self._send_sms(order, license_info)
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
        """发送淘宝千牛/开放 IM 客服消息。"""
        if not self.settings.taobao_app_key or not order.buyer_nick:
            return False

        open_uid = order.buyer_open_uid or order.buyer_nick
        if open_uid == order.buyer_nick:
            # 未拿到 open_uid 时尝试通过订单号查询
            queried = await self.taobao_client.get_buyer_open_uid(order.order_id)
            if queried:
                open_uid = queried

        return await self.taobao_client.send_customer_message(open_uid, message)

    async def _send_pinduoduo_message(self, order: Order, message: str) -> bool:
        """发送拼多多客服消息。"""
        if not self.settings.pinduoduo_client_id or not order.buyer_nick:
            return False

        user_id = await self.pinduoduo_client.get_buyer_user_id(order.order_id)
        if not user_id:
            return False

        return await self.pinduoduo_client.send_service_message(
            user_id, message, order_sn=order.order_id
        )

    async def _send_sms(self, order: Order, license_info: LicenseInfo) -> bool:
        """发送短信（阿里云官方 SDK）。"""
        if not order.buyer_phone:
            return False

        return await self.sms_client.send(
            phone_numbers=order.buyer_phone,
            template_param={
                "code": license_info.key,
                "expiry": license_info.expiry,
            },
        )

    async def _send_email(self, order: Order, message: str) -> bool:
        """发送邮件（异步 SMTP）。"""
        smtp_from = self.settings.smtp_from
        buyer_email = order.buyer_email
        if (
            self.settings.smtp_host is None
            or self.settings.smtp_user is None
            or self.settings.smtp_pass is None
            or smtp_from is None
            or buyer_email is None
        ):
            return False

        try:
            email_msg = MIMEMultipart()
            email_msg["From"] = smtp_from
            email_msg["To"] = buyer_email
            email_msg["Subject"] = "您的授权码已发放"
            email_msg.attach(MIMEText(message, "plain", "utf-8"))

            smtp = await self._get_smtp()
            await smtp.send_message(email_msg)
            return True
        except Exception as exc:
            logger.warning("smtp_email_failed", email=buyer_email, error=str(exc))
            self._smtp = None
            return False
