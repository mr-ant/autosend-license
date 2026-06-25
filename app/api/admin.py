"""管理 API。"""

from datetime import date, datetime, timedelta, timezone
from typing import Optional, cast

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.database import get_db
from app.models import OperationLog, Order, OrderStatus
from app.services.order import OrderProcessingError, OrderService
from app.utils.logger import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api")

security = HTTPBearer(auto_error=False)


class LoginRequest(BaseModel):
    """管理员登录请求。"""

    username: str
    password: str


class LoginResponse(BaseModel):
    """管理员登录响应。"""

    access_token: str
    token_type: str = "bearer"


def _verify_admin_password(plain: str, configured: str) -> bool:
    """校验管理员密码，支持明文或 bcrypt 哈希。"""
    if configured.startswith(("$2a$", "$2b$", "$2y$")):
        from passlib.context import CryptContext

        pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
        return cast(bool, pwd_context.verify(plain, configured))
    return plain == configured


def create_access_token(
    settings: Settings, expires_delta: Optional[timedelta] = None
) -> str:
    """生成管理员 JWT。"""
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(hours=settings.admin_token_ttl_hours)
    )
    payload = {"sub": settings.admin_username, "exp": expire}
    return cast(str, jwt.encode(payload, settings.admin_jwt_secret, algorithm="HS256"))


def get_current_admin(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    settings: Settings = Depends(get_settings),
) -> dict:
    """JWT Bearer Token 认证依赖。"""
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    try:
        payload = jwt.decode(
            token,
            settings.admin_jwt_secret,
            algorithms=["HS256"],
        )
        username = payload.get("sub")
        if username != settings.admin_username:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return {"username": username}
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid token: {exc}",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


@router.post("/auth/login", response_model=LoginResponse)
async def admin_login(
    req: LoginRequest,
    settings: Settings = Depends(get_settings),
):
    """管理员登录，获取 JWT。"""
    if req.username != settings.admin_username or not _verify_admin_password(
        req.password, settings.admin_password
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
        )

    token = create_access_token(settings)
    logger.info("admin_login_success", username=req.username)
    return LoginResponse(access_token=token)


@router.get("/orders")
async def list_orders(
    db: AsyncSession = Depends(get_db),
    status_filter: Optional[str] = Query(None, alias="status"),
    platform: Optional[str] = Query(None),
    sku: Optional[str] = Query(None),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    admin: dict = Depends(get_current_admin),
):
    """查询订单列表。"""
    query = select(Order).order_by(Order.created_at.desc())

    if status_filter:
        query = query.where(Order.status == status_filter)
    if platform:
        query = query.where(Order.platform == platform)
    if sku:
        query = query.where(Order.product_sku == sku)
    if start_date:
        query = query.where(
            Order.created_at >= datetime.combine(start_date, datetime.min.time())
        )
    if end_date:
        query = query.where(
            Order.created_at <= datetime.combine(end_date, datetime.max.time())
        )

    result = await db.execute(query.offset(offset).limit(limit))
    orders = result.scalars().all()
    return {"items": orders, "limit": limit, "offset": offset}


@router.get("/orders/{order_id}")
async def get_order(
    order_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
):
    """查询单个订单详情。"""
    order = await db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.post("/orders/{order_id}/retry")
async def retry_order(
    order_id: int,
    db: AsyncSession = Depends(get_db),
    admin: dict = Depends(get_current_admin),
):
    """手动重试失败订单。"""
    order = await db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    service = OrderService(db)
    try:
        if order.status == OrderStatus.REFUNDED.value:
            return await service.process_refund(order)
        return await service.process_paid_order(order)
    except OrderProcessingError as exc:
        logger.error("manual_retry_failed", order_id=order_id, error=str(exc))
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/statistics")
async def get_statistics(
    db: AsyncSession = Depends(get_db),
    stats_date: Optional[date] = Query(None),
    admin: dict = Depends(get_current_admin),
):
    """统计信息。"""
    stats_date = stats_date or date.today()
    start = datetime.combine(stats_date, datetime.min.time())
    end = datetime.combine(stats_date, datetime.max.time())

    total = await db.scalar(
        select(func.count()).where(Order.created_at >= start, Order.created_at <= end)
    )
    completed = await db.scalar(
        select(func.count()).where(
            Order.created_at >= start,
            Order.created_at <= end,
            Order.status == OrderStatus.COMPLETED.value,
        )
    )
    failed = await db.scalar(
        select(func.count()).where(
            Order.created_at >= start,
            Order.created_at <= end,
            Order.status == OrderStatus.FAILED.value,
        )
    )
    refunded = await db.scalar(
        select(func.count()).where(
            Order.created_at >= start,
            Order.created_at <= end,
            Order.status == OrderStatus.REFUNDED.value,
        )
    )

    success_rate = None
    if total and total > 0:
        success_rate = round((completed or 0) / total, 4)

    return {
        "date": stats_date.isoformat(),
        "total": total,
        "completed": completed,
        "failed": failed,
        "refunded": refunded,
        "success_rate": success_rate,
    }


@router.get("/logs")
async def list_logs(
    db: AsyncSession = Depends(get_db),
    order_id: Optional[int] = Query(None),
    action: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    admin: dict = Depends(get_current_admin),
):
    """查询操作日志。"""
    query = select(OperationLog).order_by(OperationLog.created_at.desc())
    if order_id:
        query = query.where(OperationLog.order_id == order_id)
    if action:
        query = query.where(OperationLog.action == action)

    result = await db.execute(query.offset(offset).limit(limit))
    return {"items": result.scalars().all(), "limit": limit, "offset": offset}
