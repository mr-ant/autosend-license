"""管理 API。"""

import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Optional, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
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

_rate_limit_store: dict[str, list[float]] = defaultdict(list)


def _get_client_ip(request: Request) -> str:
    """获取客户端真实 IP，优先读取反向代理转发头。"""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else "unknown"


def _rate_limit(request: Request, settings: Settings) -> None:
    """单进程内存限流。

    注意：状态保存在进程内存中，多 worker（多进程）部署时每个进程独立计数，
    实际限流阈值会被放大。生产环境若使用多个 worker，请在反向代理（如 Nginx、
    Caddy）或网关层统一限流，或改用 Redis 等共享存储。
    """
    client_ip = _get_client_ip(request)
    now = time.time()
    window_start = now - settings.admin_rate_limit_window

    _rate_limit_store[client_ip] = [
        t for t in _rate_limit_store[client_ip] if t > window_start
    ]

    if len(_rate_limit_store[client_ip]) >= settings.admin_rate_limit_max_requests:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
        )
    _rate_limit_store[client_ip].append(now)


class LoginRequest(BaseModel):
    """管理员登录请求。"""

    username: str
    password: str


class LoginResponse(BaseModel):
    """管理员登录响应。"""

    access_token: str
    token_type: str = "bearer"


def _hash_password(password: str) -> str:
    """使用 bcrypt 哈希密码。"""
    from passlib.context import CryptContext

    pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
    return cast(str, pwd_context.hash(password))


def _verify_admin_password(plain: str, configured: str) -> bool:
    """校验管理员密码，支持明文或 bcrypt 哈希。

    注意：明文密码仅用于向后兼容，生产环境强烈建议使用 bcrypt 哈希。
    """
    if configured.startswith(("$2a$", "$2b$", "$2y$")):
        from passlib.context import CryptContext

        pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
        return cast(bool, pwd_context.verify(plain, configured))
    if plain == configured:
        logger.warning(
            "admin_password_plaintext_detected",
            message=(
                "建议使用 bcrypt 哈希密码以提高安全性，"
                '运行 python -c "from app.api.admin import _hash_password; '
                "print(_hash_password('your_password'))\" 生成哈希值"
            ),
        )
        return True
    return False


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
    request: Request,
    settings: Settings = Depends(get_settings),
):
    """管理员登录，获取 JWT。"""
    _rate_limit(request, settings)
    if req.username != settings.admin_username or not _verify_admin_password(
        req.password, settings.admin_password
    ):
        logger.warning("admin_login_failed", username=req.username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
        )

    token = create_access_token(settings)
    logger.info("admin_login_success", username=req.username)
    return LoginResponse(access_token=token)


@router.get("/orders")
async def list_orders(
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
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
    _rate_limit(request, settings)
    base_query = select(Order)
    count_query = select(func.count()).select_from(Order)

    filters = []
    if status_filter:
        filters.append(Order.status == status_filter)
    if platform:
        filters.append(Order.platform == platform)
    if sku:
        filters.append(Order.product_sku == sku)
    if start_date:
        filters.append(
            Order.created_at >= datetime.combine(start_date, datetime.min.time())
        )
    if end_date:
        filters.append(
            Order.created_at <= datetime.combine(end_date, datetime.max.time())
        )

    for f in filters:
        base_query = base_query.where(f)
        count_query = count_query.where(f)

    total = await db.scalar(count_query)
    result = await db.execute(
        base_query.order_by(Order.created_at.desc()).offset(offset).limit(limit)
    )
    orders = result.scalars().all()
    return {
        "items": orders,
        "total": total or 0,
        "limit": limit,
        "offset": offset,
    }


@router.get("/orders/{order_id}")
async def get_order(
    order_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    admin: dict = Depends(get_current_admin),
):
    """查询单个订单详情。"""
    _rate_limit(request, settings)
    order = await db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.post("/orders/{order_id}/retry")
async def retry_order(
    order_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    admin: dict = Depends(get_current_admin),
):
    """手动重试失败订单。已完成/已退款订单不可重试。"""
    _rate_limit(request, settings)
    order = await db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status == OrderStatus.COMPLETED.value:
        return {"status": "already_completed", "license_key": order.license_key}

    if order.status == OrderStatus.REFUNDED.value:
        raise HTTPException(
            status_code=400,
            detail="已退款订单不可重试发码，如需重新发码请新建订单",
        )

    service = OrderService(db)
    try:
        return await service.process_paid_order(order)
    except OrderProcessingError as exc:
        logger.error("manual_retry_failed", order_id=order_id, error=str(exc))
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/statistics")
async def get_statistics(
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    stats_date: Optional[date] = Query(None),
    admin: dict = Depends(get_current_admin),
):
    """统计信息。"""
    _rate_limit(request, settings)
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
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    order_id: Optional[int] = Query(None),
    action: Optional[str] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    admin: dict = Depends(get_current_admin),
):
    """查询操作日志。"""
    _rate_limit(request, settings)
    base_query = select(OperationLog)
    count_query = select(func.count()).select_from(OperationLog)

    filters = []
    if order_id:
        filters.append(OperationLog.order_id == order_id)
    if action:
        filters.append(OperationLog.action == action)

    for f in filters:
        base_query = base_query.where(f)
        count_query = count_query.where(f)

    total = await db.scalar(count_query)
    result = await db.execute(
        base_query.order_by(OperationLog.created_at.desc()).offset(offset).limit(limit)
    )
    return {
        "items": result.scalars().all(),
        "total": total or 0,
        "limit": limit,
        "offset": offset,
    }
