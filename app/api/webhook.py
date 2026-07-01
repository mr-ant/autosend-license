"""Webhook 接收端点。"""

import time
from collections import defaultdict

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

_webhook_rate_limit: dict[str, list[float]] = defaultdict(list)


def _webhook_rate_limit_check(request: Request, settings: Settings) -> None:
    """Webhook 单进程内存限流。

    注意：状态保存在进程内存中，多 worker（多进程）部署时每个进程独立计数，
    实际限流阈值会被放大。生产环境若使用多个 worker，请在反向代理（如 Nginx、
    Caddy）或网关层统一限流，或改用 Redis 等共享存储。
    """
    client_ip = request.client.host if request.client else "unknown"
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        client_ip = forwarded.split(",")[0].strip()
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        client_ip = real_ip.strip()

    now = time.time()
    window_start = now - settings.webhook_rate_limit_window
    _webhook_rate_limit[client_ip] = [
        t for t in _webhook_rate_limit[client_ip] if t > window_start
    ]
    if len(_webhook_rate_limit[client_ip]) >= settings.webhook_rate_limit_max:
        logger.warning("webhook_rate_limited", ip=client_ip)
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    _webhook_rate_limit[client_ip].append(now)


def _get_taobao_parser() -> TaobaoWebhookParser:
    return TaobaoWebhookParser()


def _get_pinduoduo_parser() -> PinduoduoWebhookParser:
    return PinduoduoWebhookParser()


def _verify_webhook_ip(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """校验 Webhook 来源 IP 是否在白名单内。

    优先使用 X-Forwarded-For 链路中的原始客户端 IP，兼容多层反向代理。
    """
    allowed = settings.webhook_allowed_ip_list
    if not allowed:
        return

    client_ip = None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        ip_list = [ip.strip() for ip in forwarded.split(",")]
        for ip in reversed(ip_list):
            if ip and not ip.startswith(("10.", "172.", "192.168.", "127.")):
                client_ip = ip
                break
        if not client_ip and ip_list:
            client_ip = ip_list[0]

    if not client_ip:
        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            client_ip = real_ip.strip()

    if not client_ip:
        client_ip = request.client.host if request.client else None

    if client_ip and client_ip in allowed:
        return

    logger.warning("webhook_ip_not_allowed", ip=client_ip)
    raise HTTPException(status_code=403, detail="IP not allowed")


@router.post("/taobao")
async def taobao_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    x_taobao_sign: str = Header(default=""),
    x_taobao_timestamp: str = Header(default=""),
    parser: TaobaoWebhookParser = Depends(_get_taobao_parser),
    _ip_ok: None = Depends(_verify_webhook_ip),
):
    """接收淘宝订单 Webhook。"""
    _webhook_rate_limit_check(request, settings)
    body = await request.body()

    if not parser.verify_signature(body, x_taobao_sign, x_taobao_timestamp):
        logger.warning("taobao_signature_invalid")
        raise HTTPException(status_code=401, detail="Invalid signature")

    payload = await request.json()
    order_data = parser.parse(payload)

    service = OrderService(db)
    order = await service.get_or_create_order(order_data)

    if order.status == "completed":
        return {"status": "already_processed"}
    if order.status == "refunded" and order_data["event_type"] == "refund":
        return {"status": "already_refunded"}
    if order.status == "refunded":
        return {"status": "already_refunded_cannot_reprocess"}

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
    settings: Settings = Depends(get_settings),
    x_pdd_sign: str = Header(default=""),
    parser: PinduoduoWebhookParser = Depends(_get_pinduoduo_parser),
    _ip_ok: None = Depends(_verify_webhook_ip),
):
    """接收拼多多订单 Webhook。"""
    _webhook_rate_limit_check(request, settings)
    body = await request.body()

    if not parser.verify_signature(body, x_pdd_sign):
        logger.warning("pinduoduo_signature_invalid")
        raise HTTPException(status_code=401, detail="Invalid signature")

    payload = await request.json()
    order_data = parser.parse(payload)

    service = OrderService(db)
    order = await service.get_or_create_order(order_data)

    if order.status == "completed":
        return {"status": "already_processed"}
    if order.status == "refunded" and order_data["event_type"] == "refund":
        return {"status": "already_refunded"}
    if order.status == "refunded":
        return {"status": "already_refunded_cannot_reprocess"}

    try:
        if order_data["event_type"] == "refund":
            return await service.process_refund(order)
        if order_data["event_type"] == "paid":
            return await service.process_paid_order(order)
        return {"status": "ignored", "reason": "event_type_not_paid_or_refund"}
    except OrderProcessingError as exc:
        logger.error("pinduoduo_order_processing_failed", error=str(exc))
        raise HTTPException(status_code=400, detail=str(exc)) from exc
