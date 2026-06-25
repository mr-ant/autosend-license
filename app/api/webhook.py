"""Webhook 接收端点。"""

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.database import get_db
from app.services.order import OrderProcessingError, OrderService
from app.services.pinduoduo import PinduoduoWebhookParser
from app.services.taobao import TaobaoWebhookParser
from app.utils.logger import get_logger

logger = get_logger(__name__)
router = APIRouter()


def _get_taobao_parser() -> TaobaoWebhookParser:
    return TaobaoWebhookParser()


def _get_pinduoduo_parser() -> PinduoduoWebhookParser:
    return PinduoduoWebhookParser()


def _verify_webhook_ip(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """校验 Webhook 来源 IP 是否在白名单内。"""
    allowed = settings.webhook_allowed_ip_list
    if not allowed:
        return

    client_ip = request.client.host if request.client else None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        client_ip = forwarded.split(",")[0].strip()

    if client_ip and client_ip in allowed:
        return

    logger.warning("webhook_ip_not_allowed", ip=client_ip)
    raise HTTPException(status_code=403, detail="IP not allowed")


@router.post("/taobao")
async def taobao_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    x_taobao_sign: str = Header(default=""),
    x_taobao_timestamp: str = Header(default=""),
    parser: TaobaoWebhookParser = Depends(_get_taobao_parser),
    _ip_ok: None = Depends(_verify_webhook_ip),
):
    """接收淘宝订单 Webhook。"""
    body = await request.body()

    if not parser.verify_signature(body, x_taobao_sign, x_taobao_timestamp):
        logger.warning("taobao_signature_invalid")
        raise HTTPException(status_code=401, detail="Invalid signature")

    payload = await request.json()
    order_data = parser.parse(payload)

    service = OrderService(db)
    order = await service.get_or_create_order(order_data)

    if order.status in ("completed", "refunded"):
        return {"status": "already_processed"}

    try:
        if order_data["event_type"] == "refund":
            return await service.process_refund(order)
        if order_data["event_type"] == "paid":
            return await service.process_paid_order(order)
        return {"status": "ignored", "reason": "event_type_not_paid_or_refund"}
    except OrderProcessingError as exc:
        logger.error("taobao_order_processing_failed", error=str(exc))
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/pinduoduo")
async def pinduoduo_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    x_pdd_sign: str = Header(default=""),
    parser: PinduoduoWebhookParser = Depends(_get_pinduoduo_parser),
    _ip_ok: None = Depends(_verify_webhook_ip),
):
    """接收拼多多订单 Webhook。"""
    body = await request.body()

    if not parser.verify_signature(body, x_pdd_sign):
        logger.warning("pinduoduo_signature_invalid")
        raise HTTPException(status_code=401, detail="Invalid signature")

    payload = await request.json()
    order_data = parser.parse(payload)

    service = OrderService(db)
    order = await service.get_or_create_order(order_data)

    if order.status in ("completed", "refunded"):
        return {"status": "already_processed"}

    try:
        if order_data["event_type"] == "refund":
            return await service.process_refund(order)
        if order_data["event_type"] == "paid":
            return await service.process_paid_order(order)
        return {"status": "ignored", "reason": "event_type_not_paid_or_refund"}
    except OrderProcessingError as exc:
        logger.error("pinduoduo_order_processing_failed", error=str(exc))
        raise HTTPException(status_code=400, detail=str(exc)) from exc
