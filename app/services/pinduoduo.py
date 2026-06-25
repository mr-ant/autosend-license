"""拼多多开放平台 API 与 Webhook 解析。"""

from typing import Any, Optional

from app.config import Settings, get_settings
from app.services.taobao import extract_license_key
from app.utils.logger import get_logger

logger = get_logger(__name__)


class PinduoduoWebhookParser:
    """拼多多 Webhook 解析器。"""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()

    def verify_signature(self, body: bytes, sign: str) -> bool:
        """验证拼多多 Webhook 签名（占位实现，需按官方文档调整）。"""
        # 拼多多签名规则较复杂，通常需要 app_secret + 参数排序后 MD5
        # 此处预留接口，实际接入时按开放平台文档实现
        logger.warning("pinduoduo_signature_verification_not_implemented")
        return bool(self.settings.pinduoduo_client_secret)

    def parse(self, payload: dict[str, Any]) -> dict[str, Any]:
        """解析拼多多订单 Webhook 数据。"""
        return {
            "platform": "pinduoduo",
            "order_id": str(payload.get("order_sn", "")),
            "buyer_nick": payload.get("buyer_nick"),
            "buyer_message": payload.get("buyer_message", ""),
            "buyer_phone": payload.get("receiver_phone") or payload.get("buyer_phone"),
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
