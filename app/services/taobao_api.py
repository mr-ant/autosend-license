"""淘宝开放平台（TOP）API 客户端。

封装 TOP 标准签名、access_token 刷新、订单查询与客服消息发送。
"""

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, cast

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.utils.logger import get_logger

logger = get_logger(__name__)

TAOBAO_GATEWAY = "https://eco.taobao.com/router/rest"
TAOBAO_TOKEN_URL = "https://oauth.taobao.com/token"


def _top_sign(params: dict[str, Any], app_secret: str, sign_method: str = "md5") -> str:
    """生成淘宝 TOP 标准签名。

    规则：
    1. 剔除 sign 与空值参数；
    2. 按参数名 ASCII 升序排序；
    3. 拼接 key+value；
    4. MD5: secret + 拼接串 + secret，转大写；
       HMAC-MD5: HMAC(secret, 拼接串)，转大写。
    """
    filtered = {
        k: v
        for k, v in params.items()
        if k != "sign" and v is not None and str(v) != ""
    }
    sorted_items = sorted(filtered.items(), key=lambda x: x[0])
    qs = "".join(f"{k}{v}" for k, v in sorted_items)

    if sign_method == "hmac-md5":
        sig = hmac.new(
            app_secret.encode("utf-8"), qs.encode("utf-8"), hashlib.md5
        ).hexdigest()
    else:
        raw = f"{app_secret}{qs}{app_secret}"
        sig = hashlib.md5(raw.encode("utf-8")).hexdigest()
    return sig.upper()


def _gmt8_now() -> str:
    """返回淘宝要求的 GMT+8 时间戳字符串。"""
    dt = datetime.now(timezone(timedelta(hours=8)))
    return dt.strftime("%Y-%m-%d %H:%M:%S")


class TaobaoAPIClient:
    """淘宝 TOP API 异步客户端。"""

    PLATFORM = "taobao"

    def __init__(
        self,
        settings: Optional[Settings] = None,
        db: Optional[AsyncSession] = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.gateway = TAOBAO_GATEWAY
        self.access_token = self.settings.taobao_access_token
        self.refresh_token = self.settings.taobao_refresh_token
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

    def _base_params(self, method: str) -> dict[str, Any]:
        return {
            "app_key": self.settings.taobao_app_key,
            "method": method,
            "format": "json",
            "v": "2.0",
            "sign_method": "md5",
            "timestamp": _gmt8_now(),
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
        self,
        method: str,
        business_params: dict[str, Any],
        use_session: bool = True,
    ) -> dict[str, Any]:
        """调用 TOP API。"""
        if not self.settings.taobao_app_key or not self.settings.taobao_app_secret:
            raise TaobaoAPIError("Taobao app_key/app_secret not configured")

        if use_session:
            await self._ensure_tokens_loaded()

        params = self._base_params(method)
        params.update(business_params)
        if use_session and self.access_token:
            params["session"] = self.access_token

        params["sign"] = _top_sign(params, self.settings.taobao_app_secret, "md5")

        client = await self._get_client()
        response = await client.post(self.gateway, data=params)
        response.raise_for_status()
        data = response.json()

        if "error_response" in data:
            err = data["error_response"]
            raise TaobaoAPIError(
                f"{err.get('msg')} ({err.get('sub_msg')})", code=err.get("code")
            )
        return cast(dict[str, Any], data)

    async def refresh_access_token(self) -> dict[str, Any]:
        """使用 refresh_token 刷新 access_token。

        注意：淘宝 token 刷新需 seller 授权，生产环境建议将 token 持久化到 Redis/DB。
        """
        if not self.refresh_token:
            raise TaobaoAPIError("Taobao refresh_token not configured")

        params = {
            "grant_type": "refresh_token",
            "refresh_token": self.refresh_token,
            "client_id": self.settings.taobao_app_key,
            "client_secret": self.settings.taobao_app_secret,
        }
        client = await self._get_client()
        response = await client.get(TAOBAO_TOKEN_URL, params=params)
        response.raise_for_status()
        data = response.json()

        if "error" in data:
            raise TaobaoAPIError(
                f"Token refresh failed: {data.get('error_description')}",
                code=data.get("error"),
            )

        self.access_token = data.get("access_token")
        self.refresh_token = data.get("refresh_token", self.refresh_token)
        await self._save_tokens()
        logger.info("taobao_token_refreshed")
        return cast(dict[str, Any], data)

    async def get_trade_fullinfo(self, tid: str) -> dict[str, Any]:
        """查询订单详情。"""
        return await self._call(
            "taobao.trade.fullinfo.get",
            {
                "fields": "tid,status,payment,refund_status,buyer_nick,buyer_open_uid",
                "tid": tid,
            },
        )

    async def send_customer_message(self, to_user_open_uid: str, content: str) -> bool:
        """发送客服消息（taobao.openim.custmsg.push）。"""
        try:
            data = await self._call(
                "taobao.openim.custmsg.push",
                {
                    "to_user": to_user_open_uid,
                    "msg_type": "0",
                    "context": json.dumps({"text": content}, ensure_ascii=False),
                },
            )
            result = data.get("openim_custmsg_push_response", {}).get("result", {})
            return bool(result.get("success"))
        except TaobaoAPIError as exc:
            logger.error("taobao_send_customer_message_failed", error=str(exc))
            return False

    async def get_buyer_open_uid(self, tid: str) -> Optional[str]:
        """通过订单号获取买家 open_uid。"""
        try:
            data = await self.get_trade_fullinfo(tid)
            trade = data.get("trade_fullinfo_get_response", {}).get("trade", {})
            return cast(
                Optional[str], trade.get("buyer_open_uid") or trade.get("buyer_nick")
            )
        except TaobaoAPIError as exc:
            logger.error("taobao_get_buyer_open_uid_failed", error=str(exc))
            return None


class TaobaoAPIError(Exception):
    """淘宝 API 异常。"""

    def __init__(self, message: str, code: Optional[str] = None) -> None:
        self.code = code
        super().__init__(message)
