"""授权码通知服务。"""

import base64
import hashlib
import hmac
import smtplib
import time
import uuid
from dataclasses import dataclass
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional
from urllib.parse import quote, urlencode

import httpx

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

        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    "https://gw.api.taobao.com/router/rest",
                    params={
                        "method": "alibaba.aliqin.lg.service.send",
                        "app_key": self.settings.taobao_app_key,
                        "sign_method": "hmac",
                        "timestamp": "",
                        "format": "json",
                        "v": "2.0",
                    },
                    data={
                        "sign": "",
                        "session": order.buyer_nick,
                        "message": message,
                    },
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                result = response.json()
                return result.get("error_response") is None
        except Exception as exc:
            logger.warning(
                "taobao_in_site_failed", buyer=order.buyer_nick, error=str(exc)
            )
            return False

    async def _send_pinduoduo_message(self, order: Order, message: str) -> bool:
        """发送拼多多站内信。"""
        if not self.settings.pinduoduo_client_id or not order.buyer_nick:
            return False

        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    "https://gw.pinduoduo.com/api/router",
                    json={
                        "client_id": self.settings.pinduoduo_client_id,
                        "access_token": self.settings.pinduoduo_client_secret,
                        "type": "pdd.message.service.send",
                        "payload": {
                            "buyer_nick": order.buyer_nick,
                            "message": message,
                        },
                    },
                )
                result = response.json()
                return result.get("error_response") is None
        except Exception as exc:
            logger.warning(
                "pinduoduo_in_site_failed", buyer=order.buyer_nick, error=str(exc)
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

        try:
            params = {
                "SignatureMethod": "HMAC-SHA256",
                "SignatureVersion": "1.0",
                "Format": "JSON",
                "AccessKeyId": self.settings.aliyun_access_key_id,
                "Timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "SignatureNonce": str(uuid.uuid4()),
                "Action": "SendSms",
                "Version": "2017-05-25",
                "PhoneNumbers": order.buyer_phone,
                "SignName": self.settings.aliyun_sms_sign_name,
                "TemplateCode": self.settings.aliyun_sms_template_code,
                "TemplateParam": '{"code":"' + message + '"}',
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
                return bool(result.get("Code") == "OK")
        except Exception as exc:
            logger.warning("aliyun_sms_failed", phone=order.buyer_phone, error=str(exc))
            return False

    async def _send_email(self, order: Order, message: str) -> bool:
        """发送邮件。"""
        smtp_host = self.settings.smtp_host
        smtp_user = self.settings.smtp_user
        smtp_pass = self.settings.smtp_pass
        smtp_from = self.settings.smtp_from
        buyer_email = order.buyer_email
        if not all([smtp_host, smtp_user, smtp_pass, smtp_from, buyer_email]):
            return False

        assert smtp_host and smtp_user and smtp_pass and smtp_from and buyer_email

        try:
            email_msg = MIMEMultipart()
            email_msg["From"] = smtp_from
            email_msg["To"] = buyer_email
            email_msg["Subject"] = "您的授权码已发放"
            email_msg.attach(MIMEText(message, "plain", "utf-8"))

            with smtplib.SMTP(smtp_host, self.settings.smtp_port) as server:
                server.starttls()
                server.login(smtp_user, smtp_pass)
                server.send_message(email_msg)

            return True
        except Exception as exc:
            logger.warning("smtp_email_failed", email=buyer_email, error=str(exc))
            return False
