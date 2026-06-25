"""淘宝开放平台 API 与 Webhook 解析。"""

import json
import re
from typing import Any, Optional
from urllib.parse import parse_qs

from app.config import Settings, get_settings
from app.services.taobao_api import _top_sign
from app.utils.logger import get_logger
from app.utils.security import constant_time_compare

logger = get_logger(__name__)

LICENSE_KEY_PATTERN = re.compile(r"[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}")
EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")


class TaobaoWebhookParser:
    """淘宝 Webhook 解析器。"""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()

    def verify_signature(
        self, body: bytes, sign: str, timestamp: Optional[str] = None
    ) -> bool:
        """验证淘宝 Webhook 签名。

        采用 TOP 标准签名算法：
        1. 剔除 sign 与空值参数；
        2. 按参数名 ASCII 升序排序；
        3. 拼接 key+value；
        4. md5(secret + 拼接串 + secret)，转大写。

        支持 JSON 请求体或 application/x-www-form-urlencoded 请求体。
        """
        secret = self.settings.taobao_app_secret
        if not secret:
            logger.warning("taobao_app_secret_not_configured")
            return False

        if not sign:
            return False

        params = self._parse_body(body)
        if params is None:
            return False

        # 若请求头带 timestamp 且请求体里没有，则参与签名
        if timestamp and "timestamp" not in params:
            params["timestamp"] = timestamp

        expected = _top_sign(params, secret, sign_method="md5")
        return constant_time_compare(sign, expected)

    @staticmethod
    def _parse_body(body: bytes) -> Optional[dict[str, Any]]:
        """解析请求体为参数字典。"""
        if not body:
            return {}

        # 优先尝试 JSON
        try:
            data = json.loads(body.decode("utf-8"))
            if isinstance(data, dict):
                return dict(data)
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass

        # 再尝试 form-urlencoded
        try:
            qs = body.decode("utf-8")
            parsed: dict[str, list[str]] = parse_qs(qs)
            if parsed:
                return {k: v[0] for k, v in parsed.items()}
        except UnicodeDecodeError:
            pass

        return None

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
            "buyer_open_uid": payload.get("buyer_open_uid"),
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
        return props.strip() or "unknown"

    @staticmethod
    def _detect_event_type(payload: dict[str, Any]) -> str:
        """根据订单状态判断事件类型。"""
        status = payload.get("status", "")
        # WAIT_SELLER_SEND_GOODS / TRADE_SUCCESS 表示已付款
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
