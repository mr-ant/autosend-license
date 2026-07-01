"""Keygen CE API 集成服务。"""

from datetime import datetime, timedelta, timezone
from typing import Any, Optional, cast
from urllib.parse import urlparse

import httpx

from app.config import Settings, get_settings
from app.models import Order
from app.utils.logger import get_logger

logger = get_logger(__name__)

ONE_YEAR_SECONDS = 365 * 24 * 60 * 60


class KeygenClient:
    """Keygen CE API 客户端。

    Keygen CE 自托管 API 约定：
    - 基础路径：{host}/api/v1/accounts/{account_id}
    - 认证：Authorization: Bearer {product_token}
    - 内容类型：application/vnd.api+json
    - 验证 License Key 为匿名端点，无需 token
    """

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        self.base_url = self.settings.keygen_api_url.rstrip("/")
        if self.base_url.endswith("/api/v1"):
            api_root = self.base_url
        else:
            api_root = f"{self.base_url}/api/v1"
        self.api_root = api_root
        self.host = urlparse(self.base_url).netloc
        self.headers = {
            "Authorization": f"Bearer {self.settings.keygen_token}",
            "Content-Type": "application/vnd.api+json",
            "Accept": "application/vnd.api+json",
            "Host": self.host,
        }
        self.anon_headers = {
            "Content-Type": "application/vnd.api+json",
            "Accept": "application/vnd.api+json",
            "Host": self.host,
        }
        self._client: Optional[httpx.AsyncClient] = None
        self._anon_client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        """获取或创建带认证的共享 httpx 客户端。"""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers=self.headers,
                timeout=30.0,
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            )
        return self._client

    async def _get_anon_client(self) -> httpx.AsyncClient:
        """获取或创建匿名共享 httpx 客户端。"""
        if self._anon_client is None or self._anon_client.is_closed:
            self._anon_client = httpx.AsyncClient(
                headers=self.anon_headers,
                timeout=30.0,
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            )
        return self._anon_client

    async def close(self) -> None:
        """关闭客户端连接池。"""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
        if self._anon_client and not self._anon_client.is_closed:
            await self._anon_client.aclose()

    def _url(self, path: str) -> str:
        account_id = self.settings.keygen_account_id
        return f"{self.api_root}/accounts/{account_id}{path}"

    async def create_license(
        self,
        policy_id: str,
        order: Order,
        max_machines: int,
        duration_seconds: int = ONE_YEAR_SECONDS,
    ) -> dict[str, Any]:
        """为订单创建新 License。"""
        expiry = datetime.now(timezone.utc) + timedelta(seconds=duration_seconds)
        payload = {
            "data": {
                "type": "licenses",
                "attributes": {
                    "name": f"{order.platform}订单 #{order.order_id}",
                    "expiry": expiry.isoformat(),
                    "metadata": {
                        "order_id": order.order_id,
                        "buyer_nick": order.buyer_nick,
                        "platform": order.platform,
                        "product_sku": order.product_sku,
                        "max_machines": max_machines,
                    },
                },
                "relationships": {
                    "policy": {"data": {"type": "policies", "id": policy_id}}
                },
            }
        }

        client = await self._get_client()
        response = await client.post(self._url("/licenses"), json=payload)
        response.raise_for_status()
        data = response.json()["data"]
        logger.info(
            "license_created",
            license_id=data["id"],
            order_id=order.id,
            platform=order.platform,
        )
        return cast(dict[str, Any], data)

    async def extend_license(
        self, license_id: str, duration_seconds: int = ONE_YEAR_SECONDS
    ) -> dict[str, Any]:
        """将 License 有效期延长指定时长。"""
        client = await self._get_client()

        get_resp = await client.get(self._url(f"/licenses/{license_id}"))
        get_resp.raise_for_status()
        current_expiry_str = get_resp.json()["data"]["attributes"].get("expiry")

        current_expiry = (
            datetime.fromisoformat(current_expiry_str)
            if current_expiry_str
            else datetime.now(timezone.utc)
        )
        if current_expiry.tzinfo is None:
            current_expiry = current_expiry.replace(tzinfo=timezone.utc)

        new_expiry = current_expiry + timedelta(seconds=duration_seconds)

        payload = {
            "data": {
                "type": "licenses",
                "id": license_id,
                "attributes": {"expiry": new_expiry.isoformat()},
            }
        }

        response = await client.patch(
            self._url(f"/licenses/{license_id}"),
            json=payload,
        )
        response.raise_for_status()
        data = response.json()["data"]
        logger.info(
            "license_extended",
            license_id=license_id,
            new_expiry=new_expiry.isoformat(),
        )
        return cast(dict[str, Any], data)

    async def suspend_license(
        self, license_id: str, reason: str = ""
    ) -> dict[str, Any]:
        """吊销（挂起）License，用于升级/降级时保留审计记录。

        使用 Keygen 的 suspended 状态而非物理删除，保留历史可追溯。
        """
        client = await self._get_client()
        payload = {
            "data": {
                "type": "licenses",
                "id": license_id,
                "attributes": {
                    "suspended": True,
                    "metadata": {
                        "revoked_reason": reason or "upgraded/downgraded",
                        "revoked_at": datetime.now(timezone.utc).isoformat(),
                    },
                },
            }
        }

        response = await client.patch(
            self._url(f"/licenses/{license_id}"),
            json=payload,
        )
        response.raise_for_status()
        data = response.json()["data"]
        logger.info("license_suspended", license_id=license_id, reason=reason)
        return cast(dict[str, Any], data)

    async def update_license_expiry(
        self, license_id: str, new_expiry: datetime
    ) -> dict[str, Any]:
        """更新 License 到期时间，用于退款宽限期。"""
        payload = {
            "data": {
                "type": "licenses",
                "id": license_id,
                "attributes": {"expiry": new_expiry.isoformat()},
            }
        }

        client = await self._get_client()
        response = await client.patch(
            self._url(f"/licenses/{license_id}"),
            json=payload,
        )
        response.raise_for_status()
        data = response.json()["data"]
        logger.info(
            "license_expiry_updated",
            license_id=license_id,
            new_expiry=new_expiry.isoformat(),
        )
        return cast(dict[str, Any], data)

    async def delete_license(self, license_id: str) -> bool:
        """物理删除 License（保留用于兼容，推荐使用 suspend_license）。"""
        client = await self._get_client()
        response = await client.delete(self._url(f"/licenses/{license_id}"))
        response.raise_for_status()
        logger.info("license_deleted", license_id=license_id)
        return response.status_code == 204

    async def validate_license(self, license_key: str) -> Optional[dict[str, Any]]:
        """验证 License Key 并返回 License 数据。"""
        payload = {
            "meta": {
                "key": license_key,
                "scope": {"product": self.settings.keygen_product_id},
            }
        }

        client = await self._get_anon_client()
        response = await client.post(
            self._url("/licenses/actions/validate-key"),
            json=payload,
        )
        response.raise_for_status()
        meta = response.json().get("meta", {})
        if meta.get("valid"):
            return cast(Optional[dict[str, Any]], meta.get("license"))
        return None

    async def get_license(self, license_id: str) -> Optional[dict[str, Any]]:
        """根据 ID 获取 License 详情。"""
        client = await self._get_client()
        response = await client.get(self._url(f"/licenses/{license_id}"))
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return cast(Optional[dict[str, Any]], response.json()["data"])
