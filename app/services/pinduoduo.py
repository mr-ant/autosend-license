"""拼多多开放平台 API 与 Webhook 解析。"""

import json
import re
from typing import Any, Optional

from app.config import Settings, get_settings
from app.services.pinduoduo_api import _pdd_webhook_sign
from app.services.taobao import extract_license_key
from app.utils.logger import get_logger
from app.utils.security import constant_time_compare

logger = get_logger(__name__)

EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")


class PinduoduoWebhookParser:
    """拼多多 Webhook 解析器。"""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()

    def verify_signature(self, body: bytes, sign: str) -> bool:
        """验证拼多多 Webhook 签名。

        规则：
        1. 排除 sign 字段；
        2. 按 key 字典序排序；
        3. http_build_query（RFC3986），末尾无 &；
        4. HMAC-SHA256(callback_secret, 拼接串)， lowercase hex。
        """
        callback_secret = self.settings.pinduoduo_callback_secret
        if not callback_secret:
            logger.warning("pinduoduo_callback_secret_not_configured")
            return False

        if not sign:
            return False

        try:
            payload = json.loads(body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            logger.warning("pinduoduo_webhook_body_parse_failed", error=str(exc))
            return False

        if not isinstance(payload, dict):
            return False

        expected = _pdd_webhook_sign(payload, callback_secret)
        return constant_time_compare(sign, expected)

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
        # 拼多多订单状态：1=待发货（已付款），2=已发货等
        status = payload.get("order_status")
        if status == 1:
            return "paid"
        if status in (5, 6):  # 退款/取消状态需按实际文档调整
            return "refund"
        return "other"


__all__ = ["PinduoduoWebhookParser", "extract_license_key"]
