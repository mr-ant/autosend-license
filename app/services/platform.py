"""平台 API 查询服务（轮询补漏时查询真实订单状态）。"""

from enum import Enum

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.services.pinduoduo_api import PinduoduoAPIClient, PinduoduoAPIError
from app.services.taobao_api import TaobaoAPIClient, TaobaoAPIError
from app.utils.logger import get_logger

logger = get_logger(__name__)


class PlatformStatus(str, Enum):
    """平台订单状态枚举。"""

    PAID = "paid"
    REFUNDED = "refunded"
    UNKNOWN = "unknown"


class PlatformQueryService:
    """平台订单状态查询服务。"""

    def __init__(
        self,
        settings: Settings | None = None,
        db: AsyncSession | None = None,
        taobao_client: TaobaoAPIClient | None = None,
        pinduoduo_client: PinduoduoAPIClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.taobao_client = taobao_client or TaobaoAPIClient(self.settings, db=db)
        self.pinduoduo_client = pinduoduo_client or PinduoduoAPIClient(
            self.settings, db=db
        )

    async def query_order_status(self, platform: str, order_id: str) -> PlatformStatus:
        """查询平台真实订单状态。"""
        if platform == "taobao":
            return await self._query_taobao_status(order_id)
        if platform == "pinduoduo":
            return await self._query_pinduoduo_status(order_id)
        return PlatformStatus.UNKNOWN

    async def _query_taobao_status(self, order_id: str) -> PlatformStatus:
        """查询淘宝订单状态。"""
        try:
            data = await self.taobao_client.get_trade_fullinfo(order_id)
            trade = data.get("trade_fullinfo_get_response", {}).get("trade", {})
            status = trade.get("status", "")
            refund_status = trade.get("refund_status", "")

            # 退款状态：SUCCESS_CLOSED/SUCCESS 表示退款成功
            if (
                refund_status in ("SUCCESS_CLOSED", "SUCCESS")
                or status == "TRADE_CLOSED"
            ):
                return PlatformStatus.REFUNDED
            if status in ("WAIT_SELLER_SEND_GOODS", "TRADE_SUCCESS", "TRADE_FINISHED"):
                return PlatformStatus.PAID
            return PlatformStatus.UNKNOWN
        except TaobaoAPIError as exc:
            logger.warning(
                "taobao_status_query_failed", order_id=order_id, error=str(exc)
            )
            return PlatformStatus.UNKNOWN

    async def _query_pinduoduo_status(self, order_id: str) -> PlatformStatus:
        """查询拼多多订单状态。"""
        try:
            data = await self.pinduoduo_client.get_order_info(order_id)
            order = data.get("order_information_get_response", {}).get("order_info", {})
            order_status = order.get("order_status")
            refund_status = order.get("refund_status")

            # 售后状态：1=退款中，2=退款成功，3=退款关闭
            if refund_status in (1, 2) or order_status in (5, 6):
                return PlatformStatus.REFUNDED
            if order_status in (1, 2, 3, 4):
                return PlatformStatus.PAID
            return PlatformStatus.UNKNOWN
        except PinduoduoAPIError as exc:
            logger.warning(
                "pinduoduo_status_query_failed", order_id=order_id, error=str(exc)
            )
            return PlatformStatus.UNKNOWN
