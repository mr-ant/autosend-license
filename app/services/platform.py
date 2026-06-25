"""平台 API 查询服务（轮询补漏时查询真实订单状态）。"""

from enum import Enum

import httpx

from app.config import Settings, get_settings
from app.utils.logger import get_logger

logger = get_logger(__name__)


class PlatformStatus(str, Enum):
    """平台订单状态枚举。"""

    PAID = "paid"
    REFUNDED = "refunded"
    UNKNOWN = "unknown"


class PlatformQueryService:
    """平台订单状态查询服务。"""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def query_order_status(self, platform: str, order_id: str) -> PlatformStatus:
        """查询平台真实订单状态。"""
        if platform == "taobao":
            return await self._query_taobao_status(order_id)
        elif platform == "pinduoduo":
            return await self._query_pinduoduo_status(order_id)
        return PlatformStatus.UNKNOWN

    async def _query_taobao_status(self, order_id: str) -> PlatformStatus:
        """查询淘宝订单状态。"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(
                    "https://gw.api.taobao.com/router/rest",
                    params={
                        "method": "taobao.trade.get",
                        "app_key": self.settings.taobao_app_key,
                        "session": self.settings.taobao_app_secret,
                        "tid": order_id,
                        "fields": "status,tid",
                    },
                )
                data = response.json()
                trade = data.get("trade", {})
                status = trade.get("status", "")

                if status in ("WAIT_SELLER_SEND_GOODS", "TRADE_SUCCESS"):
                    return PlatformStatus.PAID
                if "REFUND" in status or status == "TRADE_CLOSED":
                    return PlatformStatus.REFUNDED
                return PlatformStatus.UNKNOWN
        except Exception as exc:
            logger.warning(
                "taobao_status_query_failed", order_id=order_id, error=str(exc)
            )
            return PlatformStatus.UNKNOWN

    async def _query_pinduoduo_status(self, order_id: str) -> PlatformStatus:
        """查询拼多多订单状态。"""
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    "https://gw.pinduoduo.com/api/router",
                    json={
                        "client_id": self.settings.pinduoduo_client_id,
                        "access_token": self.settings.pinduoduo_client_secret,
                        "type": "pdd.order.status.get",
                        "payload": {"order_sn": order_id},
                    },
                )
                data = response.json()
                status = data.get("order_status", 0)

                if status == 1:
                    return PlatformStatus.PAID
                if status in (5, 6):
                    return PlatformStatus.REFUNDED
                return PlatformStatus.UNKNOWN
        except Exception as exc:
            logger.warning(
                "pinduoduo_status_query_failed", order_id=order_id, error=str(exc)
            )
            return PlatformStatus.UNKNOWN
