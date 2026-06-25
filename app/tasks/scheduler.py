"""定时轮询补漏任务。"""

from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app.config import get_settings
from app.database import AsyncSessionLocal
from app.models import Order, OrderStatus
from app.services.order import OrderService
from app.services.platform import PlatformQueryService, PlatformStatus
from app.utils.logger import get_logger

logger = get_logger(__name__)

scheduler = AsyncIOScheduler()

# 已完成订单退款检测窗口（30 天）
REFUND_POLL_WINDOW_DAYS = 30


async def poll_unprocessed_orders() -> None:
    """轮询未处理订单与可能已退款的订单。"""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=5)

    async with AsyncSessionLocal() as db:
        # 1. 处理未完成的订单（补漏）
        result = await db.execute(
            select(Order).where(
                Order.status.in_(
                    [OrderStatus.PENDING.value, OrderStatus.PROCESSING.value]
                ),
                Order.created_at <= cutoff,
                Order.retry_count < 3,
            )
        )
        unprocessed_orders = result.scalars().all()

        # 2. 检测近期已完成订单是否发生退款
        refund_window_start = now - timedelta(days=REFUND_POLL_WINDOW_DAYS)
        result = await db.execute(
            select(Order).where(
                Order.status == OrderStatus.COMPLETED.value,
                Order.processed_at >= refund_window_start,
                Order.license_id.isnot(None),
            )
        )
        completed_orders = result.scalars().all()

        orders = list(unprocessed_orders) + list(completed_orders)
        if not orders:
            return

        logger.info(
            "poll_unprocessed_orders",
            unprocessed=len(unprocessed_orders),
            refund_check=len(completed_orders),
        )

        platform_svc = PlatformQueryService(settings, db=db)
        order_svc = OrderService(db, settings=settings)

        for order in orders:
            try:
                platform_status = await platform_svc.query_order_status(
                    order.platform, order.order_id
                )

                if platform_status == PlatformStatus.REFUNDED:
                    if order.status == OrderStatus.COMPLETED.value:
                        logger.info(
                            "poll_refund_detected",
                            order_id=order.id,
                            platform=order.platform,
                        )
                    await order_svc.process_refund(order)
                elif platform_status == PlatformStatus.PAID:
                    if order.status != OrderStatus.COMPLETED.value:
                        await order_svc.process_paid_order(order)
                else:
                    logger.info(
                        "poll_order_status_unknown",
                        order_id=order.id,
                        platform_status=platform_status,
                    )
            except Exception as exc:
                logger.error(
                    "poll_process_failed",
                    order_id=order.id,
                    error=str(exc),
                )


def start_scheduler() -> None:
    """启动定时任务调度器。"""
    scheduler.add_job(
        poll_unprocessed_orders,
        "interval",
        minutes=5,
        id="poll_unprocessed_orders",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("scheduler_started")


def shutdown_scheduler() -> None:
    """关闭定时任务调度器。"""
    scheduler.shutdown()
    logger.info("scheduler_shutdown")
