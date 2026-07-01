"""拼多多开放平台 API 客户端。

封装拼多多 OAuth2、标准签名、订单/退款查询与客服消息发送。
"""

import hashlib
import hmac
from typing import Any, Optional, cast
from urllib.parse import quote, urlencode

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.utils.logger import get_logger

logger = get_logger(__name__)

PINDUODUO_GATEWAY = "https://open-api.pinduoduo.com/api/router"
PINDUODUO_TOKEN_URL = "https://open-api.pinduoduo.com/oauth/token"


def _pdd_sign(params: dict[str, Any], client_secret: str) -> str:
    """生成拼多多 API 标准 HMAC-SHA256 签名。

    规则：
    1. 剔除 sign；
    2. 按参数名 ASCII 升序排序；
    3. RFC3986 URL 编码后拼接为 key=value&key=value；
    4. 待签串 = "GET&%2F&" + url_encode(拼接串)；
    5. HMAC-SHA256(client_secret, 待签串)， lowercase hex。
    """
    filtered = {k: v for k, v in params.items() if k != "sign" and v is not None}
    sorted_items = sorted(filtered.items(), key=lambda x: x[0])
    encoded = "&".join(
        f"{quote(str(k), safe='')}={quote(str(v), safe='')}" for k, v in sorted_items
    )
    string_to_sign = f"GET&%2F&{quote(encoded, safe='')}"
    sig = hmac.new(
        client_secret.encode("utf-8"),
        string_to_sign.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return sig


def _pdd_webhook_sign(payload: dict[str, Any], callback_secret: str) -> str:
    """拼多多 Webhook 回调签名验证用（生成期望签名）。

    规则：
    1. 排除 sign 字段；
    2. 按 key 字典序排序；
    3. http_build_query（RFC3986），末尾无 &；
    4. HMAC-SHA256(callback_secret, 拼接串)， lowercase hex。
    """
    filtered = {k: v for k, v in payload.items() if k != "sign"}
    sorted_items = sorted(filtered.items(), key=lambda x: x[0])
    qs = urlencode(sorted_items, quote_via=quote)
    return hmac.new(
        callback_secret.encode("utf-8"), qs.encode("utf-8"), hashlib.sha256
    ).hexdigest()


class PinduoduoAPIClient:
    """拼多多开放平台 API 异步客户端。"""

    PLATFORM = "pinduoduo"

    def __init__(
        self,
        settings: Optional[Settings] = None,
        db: Optional[AsyncSession] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.access_token = self.settings.pinduoduo_access_token
        self.refresh_token = self.settings.pinduoduo_refresh_token
        self._token_store: Optional[Any] = None
        self._tokens_loaded = False
        self._client: Optional[httpx.AsyncClient] = None
        if db is not None:
            from app.services.token_store import TokenStore

            self._token_store = TokenStore(db)

    async def _get_client(self) -> httpx.AsyncClient:
        """获取或创建共享 httpx 客户端。"""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=30.0,
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            )
        return self._client

    async def close(self) -> None:
        """关闭客户端连接池。"""
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    def _base_params(self, api_type: str) -> dict[str, Any]:
        import time

        return {
            "type": api_type,
            "client_id": self.settings.pinduoduo_client_id,
            "access_token": self.access_token,
            "timestamp": str(int(time.time())),
            "data_type": "JSON",
            "version": "V1",
        }

    async def _ensure_tokens_loaded(self) -> None:
        """首次调用时从数据库加载 token（如配置了持久化存储）。"""
        if self._tokens_loaded or self._token_store is None:
            return
        access_token = await self._token_store.load(self.PLATFORM, "access_token")
        refresh_token = await self._token_store.load(self.PLATFORM, "refresh_token")
        if access_token:
            self.access_token = access_token
        if refresh_token:
            self.refresh_token = refresh_token
        self._tokens_loaded = True

    async def _save_tokens(self) -> None:
        """将当前 token 持久化到数据库（不自动commit，由调用方控制）。"""
        if self._token_store is None:
            return
        if self.access_token:
            await self._token_store.save(
                self.PLATFORM, "access_token", self.access_token, autocommit=False
            )
        if self.refresh_token:
            await self._token_store.save(
                self.PLATFORM, "refresh_token", self.refresh_token, autocommit=False
            )

    async def _call(
        self, api_type: str, business_params: dict[str, Any]
    ) -> dict[str, Any]:
        """调用拼多多 API。"""
        if (
            not self.settings.pinduoduo_client_id
            or not self.settings.pinduoduo_client_secret
        ):
            raise PinduoduoAPIError("Pinduoduo client_id/client_secret not configured")

        await self._ensure_tokens_loaded()

        params = self._base_params(api_type)

        payload = {
            **params,
            **business_params,
        }
        payload["sign"] = _pdd_sign(payload, self.settings.pinduoduo_client_secret)

        client = await self._get_client()
        response = await client.post(PINDUODUO_GATEWAY, json=payload)
        response.raise_for_status()
        data = response.json()

        if data.get("error_response"):
            err = data["error_response"]
            raise PinduoduoAPIError(
                f"{err.get('error_msg')} ({err.get('sub_msg')})",
                code=err.get("error_code"),
            )
        return cast(dict[str, Any], data)

    async def refresh_access_token(self) -> dict[str, Any]:
        """使用 refresh_token 刷新 access_token。"""
        if not self.refresh_token:
            raise PinduoduoAPIError("Pinduoduo refresh_token not configured")

        body = {
            "client_id": self.settings.pinduoduo_client_id,
            "client_secret": self.settings.pinduoduo_client_secret,
            "grant_type": "refresh_token",
            "refresh_token": self.refresh_token,
        }
        client = await self._get_client()
        response = await client.post(PINDUODUO_TOKEN_URL, json=body)
        response.raise_for_status()
        data = response.json()

        if "error" in data or "access_token" not in data:
            raise PinduoduoAPIError(
                f"Token refresh failed: {data.get('error_description', data)}"
            )

        self.access_token = data["access_token"]
        self.refresh_token = data.get("refresh_token", self.refresh_token)
        await self._save_tokens()
        logger.info("pinduoduo_token_refreshed")
        return cast(dict[str, Any], data)

    async def get_order_info(self, order_sn: str) -> dict[str, Any]:
        """查询订单详情。"""
        return await self._call(
            "pdd.order.information.get",
            {"order_sn": order_sn},
        )

    async def get_buyer_user_id(self, order_sn: str) -> Optional[str]:
        """通过订单号获取买家 user_id。"""
        try:
            data = await self.get_order_info(order_sn)
            order = data.get("order_information_get_response", {}).get("order_info", {})
            return cast(Optional[str], order.get("user_id") or order.get("buyer_id"))
        except PinduoduoAPIError as exc:
            logger.error("pinduoduo_get_buyer_user_id_failed", error=str(exc))
            return None

    async def get_refund_list(
        self, start_updated_at: int, end_updated_at: int
    ) -> dict[str, Any]:
        """查询售后列表（增量）。"""
        return await self._call(
            "pdd.refund.list.increment.get",
            {
                "start_updated_at": start_updated_at,
                "end_updated_at": end_updated_at,
                "page_size": 100,
            },
        )

    async def send_service_message(
        self, user_id: str, content: str, order_sn: Optional[str] = None
    ) -> bool:
        """发送客服消息（pdd.service.message.push）。"""
        try:
            params: dict[str, Any] = {
                "user_id": user_id,
                "msg_type": "text",
                "content": content,
            }
            if order_sn:
                params["order_sn"] = order_sn
            data = await self._call("pdd.service.message.push", params)
            return bool(
                data.get("service_message_push_response", {}).get("is_success", False)
            )
        except PinduoduoAPIError as exc:
            logger.error("pinduoduo_send_service_message_failed", error=str(exc))
            return False


class PinduoduoAPIError(Exception):
    """拼多多 API 异常。"""

    def __init__(self, message: str, code: Optional[str] = None) -> None:
        self.code = code
        super().__init__(message)
