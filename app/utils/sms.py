"""阿里云短信发送工具（基于官方 SDK）。"""

import json
from typing import Optional

from alibabacloud_dysmsapi20170525 import models as dysmsapi_models
from alibabacloud_dysmsapi20170525.client import Client as DysmsapiClient
from alibabacloud_tea_openapi import models as open_api_models

from app.config import Settings, get_settings
from app.utils.logger import get_logger

logger = get_logger(__name__)


class SmsClient:
    """阿里云短信客户端封装。"""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self._client: Optional[DysmsapiClient] = None

    def _get_client(self) -> Optional[DysmsapiClient]:
        """懒加载短信客户端。"""
        if self._client is not None:
            return self._client

        access_key_id = self.settings.aliyun_access_key_id
        access_key_secret = self.settings.aliyun_access_key_secret
        if not access_key_id or not access_key_secret:
            return None

        config = open_api_models.Config(
            access_key_id=access_key_id,
            access_key_secret=access_key_secret,
        )
        config.endpoint = "dysmsapi.aliyuncs.com"
        self._client = DysmsapiClient(config)
        return self._client

    async def send(
        self,
        phone_numbers: str,
        template_param: dict[str, str],
        sign_name: Optional[str] = None,
        template_code: Optional[str] = None,
    ) -> bool:
        """发送短信。

        Args:
            phone_numbers: 接收手机号，多个以英文逗号分隔。
            template_param: 短信模板参数。
            sign_name: 短信签名，默认使用配置值。
            template_code: 短信模板 code，默认使用配置值。
        """
        client = self._get_client()
        sign_name = sign_name or self.settings.aliyun_sms_sign_name
        template_code = template_code or self.settings.aliyun_sms_template_code

        if not client or not sign_name or not template_code:
            logger.warning("sms_not_configured")
            return False

        try:
            request = dysmsapi_models.SendSmsRequest(
                phone_numbers=phone_numbers,
                sign_name=sign_name,
                template_code=template_code,
                template_param=json.dumps(template_param, ensure_ascii=False),
            )
            response = await client.send_sms_async(request)
            body = response.body
            if body and body.code == "OK":
                logger.info("sms_sent", phone=phone_numbers)
                return True

            logger.warning(
                "sms_send_failed",
                phone=phone_numbers,
                code=body.code if body else None,
                message=body.message if body else None,
            )
            return False
        except Exception as exc:
            logger.error("sms_send_exception", phone=phone_numbers, error=str(exc))
            return False
