"""定时轮询补漏任务。"""

from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app.config import get_settings
from app.database import AsyncSessionLocal
from app.models import Order, OrderStatus
from app.services.order import OrderService
from app.utils.logger import get_logger

logger = get_logger(__name__)

scheduler = AsyncIOScheduler()


async def poll_unprocessed_orders() -> None:
    """轮询未处理订单与可能已退款的订单。"""
    settings = get_settings()
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=5)

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Order).where(
                Order.status.in_([OrderStatus.PENDING.value, OrderStatus.FAILED.value]),
                Order.created_at <= cutoff,
                Order.retry_count < 3,
            )
        )
        orders = result.scalars().all()

        if not orders:
            return

        logger.info("poll_unprocessed_orders", count=len(orders))

        service = OrderService(db, settings=settings)
        for order in orders:
            try:
                # 简化：生产环境应调用平台 API 查询真实状态
                # 此处仅重试处理未完成的付款订单
                await service.process_paid_order(order)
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
