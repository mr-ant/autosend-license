"""淘宝开放平台 API 与 Webhook 解析。"""

import hashlib
import hmac
import re
from typing import Any, Optional

from app.config import Settings, get_settings
from app.utils.logger import get_logger

logger = get_logger(__name__)

LICENSE_KEY_PATTERN = re.compile(r"[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}")
EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")


class TaobaoWebhookParser:
    """淘宝 Webhook 解析器。"""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()

    def verify_signature(self, body: bytes, sign: str, timestamp: str) -> bool:
        """验证淘宝 Webhook 签名。"""
        secret = self.settings.taobao_app_secret
        if not secret:
            logger.warning("taobao_app_secret_not_configured")
            return False

        expected = hmac.new(
            secret.encode(),
            f"{timestamp}".encode() + body,
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(sign, expected)

    def parse(self, payload: dict[str, Any]) -> dict[str, Any]:
        """解析淘宝订单 Webhook 数据。"""
        buyer_message = payload.get("buyer_message", "")
        buyer_email = payload.get("buyer_email")
        if not buyer_email:
            match = EMAIL_PATTERN.search(buyer_message)
            buyer_email = match.group(0) if match else None

        return {
            "platform": "taobao",
            "order_id": str(payload.get("tid", "")),
            "buyer_nick": payload.get("buyer_nick"),
            "buyer_message": buyer_message,
            "buyer_phone": payload.get("buyer_phone"),
            "buyer_email": buyer_email,
            "amount": (
                float(payload.get("payment", 0)) if payload.get("payment") else None
            ),
            "product_sku": payload.get("sku_id")
            or self._extract_sku_from_props(payload.get("sku_properties_name", "")),
            "product_name": payload.get("sku_properties_name"),
            "status": payload.get("status"),
            "event_type": self._detect_event_type(payload),
            "raw": payload,
        }

    @staticmethod
    def _extract_sku_from_props(props: str) -> str:
        """从 SKU 属性字符串中提取 SKU 标识。"""
        # 简单实现：返回整个字符串作为 SKU 占位
        return props.strip() or "unknown"

    @staticmethod
    def _detect_event_type(payload: dict[str, Any]) -> str:
        """根据订单状态判断事件类型。"""
        status = payload.get("status", "")
        # WAIT_SELLER_SEND_GOODS 表示已付款
        if status in ("WAIT_SELLER_SEND_GOODS", "TRADE_SUCCESS"):
            return "paid"
        # 退款相关状态
        if "REFUND" in status or status == "TRADE_CLOSED":
            return "refund"
        return "other"


def extract_license_key(text: str) -> Optional[str]:
    """从文本中提取 License Key。"""
    match = LICENSE_KEY_PATTERN.search(text)
    return match.group(0) if match else None
