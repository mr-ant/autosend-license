"""拼多多开放平台 API 与 Webhook 解析。"""

import hashlib
import hmac
import re
from typing import Any, Optional

from app.config import Settings, get_settings
from app.services.taobao import extract_license_key
from app.utils.logger import get_logger

logger = get_logger(__name__)

EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")


class PinduoduoWebhookParser:
    """拼多多 Webhook 解析器。"""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()

    def verify_signature(self, body: bytes, sign: str) -> bool:
        """验证拼多多 Webhook 签名。

        签名算法：md5(client_id + body + client_secret)
        参考：https://open.pinduoduo.com/application/document/browse?idStr=xxx
        """
        secret = self.settings.pinduoduo_client_secret
        client_id = self.settings.pinduoduo_client_id
        if not secret or not client_id:
            logger.warning("pinduoduo_credentials_not_configured")
            return False

        expected = hashlib.md5(
            f"{client_id}{body.decode()}{secret}".encode()
        ).hexdigest()
        return hmac.compare_digest(sign, expected)

    def parse(self, payload: dict[str, Any]) -> dict[str, Any]:
        """解析拼多多订单 Webhook 数据。"""
        buyer_message = payload.get("buyer_message", "")
        buyer_email = payload.get("buyer_email")
        if not buyer_email:
            match = EMAIL_PATTERN.search(buyer_message)
            buyer_email = match.group(0) if match else None

        return {
            "platform": "pinduoduo",
            "order_id": str(payload.get("order_sn", "")),
            "buyer_nick": payload.get("buyer_nick"),
            "buyer_message": buyer_message,
            "buyer_phone": payload.get("receiver_phone") or payload.get("buyer_phone"),
            "buyer_email": buyer_email,
            "amount": (
                payload.get("goods_price", 0) / 100
                if payload.get("goods_price")
                else None
            ),
            "product_sku": payload.get("sku_id"),
            "product_name": payload.get("goods_name"),
            "status": str(payload.get("order_status", "")),
            "event_type": self._detect_event_type(payload),
            "raw": payload,
        }

    @staticmethod
    def _detect_event_type(payload: dict[str, Any]) -> str:
        """根据订单状态判断事件类型。"""
        # 拼多多订单状态：1=待发货（已付款），2=已发货，等
        status = payload.get("order_status")
        if status == 1:
            return "paid"
        if status in (5, 6):  # 退款/取消状态需按实际文档调整
            return "refund"
        return "other"


__all__ = ["PinduoduoWebhookParser", "extract_license_key"]
