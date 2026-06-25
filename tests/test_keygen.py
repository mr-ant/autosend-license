"""Keygen CE API 客户端测试。"""

from datetime import datetime, timedelta, timezone

import pytest

from app.config import Settings
from app.models import Order
from app.services.keygen import KeygenClient


@pytest.fixture
def keygen_settings():
    return Settings(
        keygen_api_url="https://api.update.ttmeow.com",
        keygen_account_id="test_account",
        keygen_token="test_token",
        keygen_product_id="test_product",
        database_url="sqlite+aiosqlite:///:memory:",
        sku_pro_1y="sku_pro_1year",
        sku_enterprise_1y="sku_enterprise_1year",
        admin_jwt_secret="test",
    )


@pytest.fixture
def sample_order():
    return Order(
        id=1,
        platform="taobao",
        order_id="T001",
        buyer_nick="user1",
        product_sku="sku_pro_1year",
    )


class TestKeygenClient:
    """KeygenClient 测试。"""

    @pytest.mark.asyncio
    async def test_create_license(self, httpx_mock, keygen_settings, sample_order):
        """创建 License 应发送正确请求并返回数据。"""
        httpx_mock.add_response(
            url="https://api.update.ttmeow.com/api/v1/accounts/test_account/licenses",
            json={
                "data": {
                    "id": "lic_123",
                    "attributes": {"key": "ABCD-1234-EFGH-5678"},
                }
            },
        )

        client = KeygenClient(keygen_settings)
        data = await client.create_license("policy_123", sample_order, max_machines=2)

        assert data["id"] == "lic_123"
        assert data["attributes"]["key"] == "ABCD-1234-EFGH-5678"

        request = httpx_mock.get_request()
        assert request.headers["authorization"] == "Bearer test_token"
        assert request.headers["content-type"] == "application/vnd.api+json"
        assert request.headers["accept"] == "application/vnd.api+json"

    @pytest.mark.asyncio
    async def test_extend_license(self, httpx_mock, keygen_settings):
        """续期 License 应基于当前有效期延长一年。"""
        current_expiry = datetime.now(timezone.utc) + timedelta(days=30)
        httpx_mock.add_response(
            url="https://api.update.ttmeow.com/api/v1/accounts/test_account/licenses/lic_123",
            json={"data": {"attributes": {"expiry": current_expiry.isoformat()}}},
        )
        httpx_mock.add_response(
            url="https://api.update.ttmeow.com/api/v1/accounts/test_account/licenses/lic_123",
            json={
                "data": {
                    "id": "lic_123",
                    "attributes": {"expiry": "2027-01-01T00:00:00+00:00"},
                }
            },
        )

        client = KeygenClient(keygen_settings)
        data = await client.extend_license("lic_123")

        assert data["id"] == "lic_123"

    @pytest.mark.asyncio
    async def test_update_license_expiry(self, httpx_mock, keygen_settings):
        """更新 License 有效期。"""
        new_expiry = datetime.now(timezone.utc) + timedelta(days=30)
        httpx_mock.add_response(
            url="https://api.update.ttmeow.com/api/v1/accounts/test_account/licenses/lic_123",
            json={
                "data": {
                    "id": "lic_123",
                    "attributes": {"expiry": new_expiry.isoformat()},
                }
            },
        )

        client = KeygenClient(keygen_settings)
        data = await client.update_license_expiry("lic_123", new_expiry)

        assert data["id"] == "lic_123"

    @pytest.mark.asyncio
    async def test_delete_license(self, httpx_mock, keygen_settings):
        """删除 License 应返回 True。"""
        httpx_mock.add_response(
            url="https://api.update.ttmeow.com/api/v1/accounts/test_account/licenses/lic_123",
            status_code=204,
        )

        client = KeygenClient(keygen_settings)
        result = await client.delete_license("lic_123")

        assert result is True

    @pytest.mark.asyncio
    async def test_validate_license_valid(self, httpx_mock, keygen_settings):
        """验证有效 License Key。"""
        httpx_mock.add_response(
            url="https://api.update.ttmeow.com/api/v1/accounts/test_account/licenses/actions/validate-key",
            json={
                "meta": {
                    "valid": True,
                    "license": {
                        "id": "lic_123",
                        "attributes": {"key": "ABCD-1234-EFGH-5678"},
                    },
                }
            },
        )

        client = KeygenClient(keygen_settings)
        result = await client.validate_license("ABCD-1234-EFGH-5678")

        assert result is not None
        assert result["id"] == "lic_123"

    @pytest.mark.asyncio
    async def test_validate_license_invalid(self, httpx_mock, keygen_settings):
        """验证无效 License Key 返回 None。"""
        httpx_mock.add_response(
            url="https://api.update.ttmeow.com/api/v1/accounts/test_account/licenses/actions/validate-key",
            json={"meta": {"valid": False}},
        )

        client = KeygenClient(keygen_settings)
        result = await client.validate_license("INVALID-KEY")

        assert result is None

    @pytest.mark.asyncio
    async def test_get_license(self, httpx_mock, keygen_settings):
        """根据 ID 获取 License。"""
        httpx_mock.add_response(
            url="https://api.update.ttmeow.com/api/v1/accounts/test_account/licenses/lic_123",
            json={
                "data": {
                    "id": "lic_123",
                    "attributes": {"key": "ABCD-1234-EFGH-5678"},
                }
            },
        )

        client = KeygenClient(keygen_settings)
        result = await client.get_license("lic_123")

        assert result is not None
        assert result["id"] == "lic_123"

    @pytest.mark.asyncio
    async def test_get_license_not_found(self, httpx_mock, keygen_settings):
        """License 不存在返回 None。"""
        httpx_mock.add_response(
            url="https://api.update.ttmeow.com/api/v1/accounts/test_account/licenses/lic_missing",
            status_code=404,
        )

        client = KeygenClient(keygen_settings)
        result = await client.get_license("lic_missing")

        assert result is None
