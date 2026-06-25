"""签名验证测试。"""

import hashlib

import pytest

from app.config import Settings
from app.services.pinduoduo import PinduoduoWebhookParser


class TestPinduoduoSignature:
    """拼多多签名验证测试。"""

    @pytest.fixture
    def settings(self):
        return Settings(
            keygen_api_url="https://api.update.ttmeow.com",
            keygen_product_token="test",
            keygen_product_id="test",
            database_url="sqlite+aiosqlite:///:memory:",
            sku_pro_1y="sku_pro_1year",
            sku_enterprise_1y="sku_enterprise_1year",
            admin_jwt_secret="test",
            pinduoduo_client_id="pdd_client_id",
            pinduoduo_client_secret="pdd_client_secret",
        )

    def test_invalid_signature_returns_false(self, settings):
        """签名不匹配时返回 False。"""
        parser = PinduoduoWebhookParser(settings)
        body = b'{"order_sn":"123"}'
        invalid_sign = "invalid_sign_here"
        assert parser.verify_signature(body, invalid_sign) is False

    def test_valid_signature_returns_true(self, settings):
        """签名匹配时返回 True（需要正确的签名算法）。"""
        parser = PinduoduoWebhookParser(settings)
        body = b'{"order_sn":"123"}'

        # 拼多多签名：client_id + body + client_secret 的 MD5
        raw = (
            settings.pinduoduo_client_id.encode()
            + body
            + settings.pinduoduo_client_secret.encode()
        )
        correct_sign = hashlib.md5(raw).hexdigest()

        assert parser.verify_signature(body, correct_sign) is True
