"""Webhook 端点测试。"""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api import webhook
from app.config import Settings
from app.database import get_db
from app.main import app
from app.services.taobao_api import _top_sign


@pytest.fixture
def webhook_settings():
    return Settings(
        keygen_api_url="https://api.update.ttmeow.com",
        keygen_account_id="test_account",
        keygen_token="test",
        keygen_product_id="test",
        database_url="sqlite+aiosqlite:///:memory:",
        sku_pro_1y="sku_pro_1year",
        sku_enterprise_1y="sku_enterprise_1year",
        admin_jwt_secret="test",
        taobao_app_secret="taobao_secret",
        pinduoduo_callback_secret="pdd_callback_secret",
    )


def _taobao_sign_payload(payload: dict, secret: str) -> str:
    """生成淘宝 Webhook 测试签名。"""
    return _top_sign(payload, secret, sign_method="md5")


class TestTaobaoWebhook:
    """淘宝 Webhook 端点测试。"""

    def test_invalid_signature_returns_401(self, db, webhook_settings):
        """签名无效返回 401。"""
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[webhook._get_taobao_parser] = lambda: (
            webhook.TaobaoWebhookParser(webhook_settings)
        )
        app.dependency_overrides[webhook._verify_webhook_ip] = lambda: None

        client = TestClient(app)
        payload = {"tid": "T001", "status": "TRADE_SUCCESS"}
        response = client.post(
            "/webhook/taobao",
            json=payload,
            headers={"x-taobao-sign": "invalid_sign"},
        )

        assert response.status_code == 401
        app.dependency_overrides.clear()

    def test_valid_paid_webhook_processes_order(self, db, webhook_settings):
        """签名有效且为已付款事件时处理订单。"""
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[webhook._get_taobao_parser] = lambda: (
            webhook.TaobaoWebhookParser(webhook_settings)
        )
        app.dependency_overrides[webhook._verify_webhook_ip] = lambda: None

        payload = {
            "tid": "T001",
            "status": "TRADE_SUCCESS",
            "buyer_nick": "user1",
            "sku_id": "sku_pro_1year",
        }
        sign = _taobao_sign_payload(payload, webhook_settings.taobao_app_secret)

        with patch("app.api.webhook.OrderService") as mock_service_class:
            mock_service = AsyncMock()
            mock_service.get_or_create_order = AsyncMock(
                return_value=AsyncMock(
                    id=1,
                    status="pending",
                    license_id=None,
                    platform="taobao",
                    order_id="T001",
                )
            )
            mock_service.process_paid_order = AsyncMock(
                return_value={"status": "success"}
            )
            mock_service_class.return_value = mock_service

            client = TestClient(app)
            response = client.post(
                "/webhook/taobao",
                json=payload,
                headers={"x-taobao-sign": sign},
            )

        assert response.status_code == 200
        mock_service.process_paid_order.assert_called_once()
        app.dependency_overrides.clear()

    def test_refund_webhook_processes_refund(self, db, webhook_settings):
        """退款事件处理退款。"""
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[webhook._get_taobao_parser] = lambda: (
            webhook.TaobaoWebhookParser(webhook_settings)
        )
        app.dependency_overrides[webhook._verify_webhook_ip] = lambda: None

        payload = {"tid": "T001", "status": "TRADE_CLOSED"}
        sign = _taobao_sign_payload(payload, webhook_settings.taobao_app_secret)

        with patch("app.api.webhook.OrderService") as mock_service_class:
            mock_service = AsyncMock()
            mock_service.get_or_create_order = AsyncMock(
                return_value=AsyncMock(
                    id=1,
                    status="pending",
                    license_id="lic_123",
                    platform="taobao",
                    order_id="T001",
                )
            )
            mock_service.process_refund = AsyncMock(
                return_value={"status": "refund_processed"}
            )
            mock_service_class.return_value = mock_service

            client = TestClient(app)
            response = client.post(
                "/webhook/taobao",
                json=payload,
                headers={"x-taobao-sign": sign},
            )

        assert response.status_code == 200
        mock_service.process_refund.assert_called_once()
        app.dependency_overrides.clear()

    def test_already_processed_order_returns_already_processed(
        self, db, webhook_settings
    ):
        """已处理订单返回 already_processed。"""
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[webhook._get_taobao_parser] = lambda: (
            webhook.TaobaoWebhookParser(webhook_settings)
        )
        app.dependency_overrides[webhook._verify_webhook_ip] = lambda: None

        payload = {"tid": "T001", "status": "TRADE_SUCCESS"}
        sign = _taobao_sign_payload(payload, webhook_settings.taobao_app_secret)

        with patch("app.api.webhook.OrderService") as mock_service_class:
            mock_service = AsyncMock()
            mock_service.get_or_create_order = AsyncMock(
                return_value=AsyncMock(
                    id=1,
                    status="completed",
                    license_id="lic_123",
                    platform="taobao",
                    order_id="T001",
                )
            )
            mock_service_class.return_value = mock_service

            client = TestClient(app)
            response = client.post(
                "/webhook/taobao",
                json=payload,
                headers={"x-taobao-sign": sign},
            )

        assert response.status_code == 200
        assert response.json()["status"] == "already_processed"
        mock_service.process_paid_order.assert_not_called()
        app.dependency_overrides.clear()


class TestWebhookIPWhitelist:
    """Webhook IP 白名单测试。"""

    def test_allowed_ip_passes(self, webhook_settings):
        """白名单内的 IP 通过校验。"""
        settings = webhook_settings.model_copy(
            update={"webhook_allowed_ips": "127.0.0.1"}
        )
        from unittest.mock import MagicMock

        from fastapi import Request

        request = MagicMock(spec=Request)
        request.client.host = "127.0.0.1"
        request.headers = {}

        # 不应抛出异常
        webhook._verify_webhook_ip(request, settings)

    def test_disallowed_ip_blocked(self, webhook_settings):
        """不在白名单的 IP 被阻止。"""
        settings = webhook_settings.model_copy(
            update={"webhook_allowed_ips": "10.0.0.1"}
        )
        from unittest.mock import MagicMock

        from fastapi import HTTPException, Request

        request = MagicMock(spec=Request)
        request.client.host = "127.0.0.1"
        request.headers = {}

        with pytest.raises(HTTPException) as exc_info:
            webhook._verify_webhook_ip(request, settings)

        assert exc_info.value.status_code == 403
