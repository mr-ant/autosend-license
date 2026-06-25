"""签名验证测试。"""

import pytest

from app.config import Settings
from app.services.pinduoduo import PinduoduoWebhookParser
from app.services.pinduoduo_api import _pdd_webhook_sign
from app.services.taobao import TaobaoWebhookParser
from app.services.taobao_api import _top_sign


class TestPinduoduoSignature:
    """拼多多签名验证测试。"""

    @pytest.fixture
    def settings(self):
        return Settings(
            keygen_api_url="https://api.update.ttmeow.com",
            keygen_account_id="test_account",
            keygen_token="test",
            keygen_product_id="test",
            database_url="sqlite+aiosqlite:///:memory:",
            sku_pro_1y="sku_pro_1year",
            sku_enterprise_1y="sku_enterprise_1year",
            admin_jwt_secret="test",
            pinduoduo_callback_secret="pdd_callback_secret",
        )

    def test_invalid_signature_returns_false(self, settings):
        """签名不匹配时返回 False。"""
        parser = PinduoduoWebhookParser(settings)
        body = b'{"order_sn":"123"}'
        invalid_sign = "invalid_sign_here"
        assert parser.verify_signature(body, invalid_sign) is False

    def test_valid_signature_returns_true(self, settings):
        """签名匹配时返回 True（HMAC-SHA256 + callback_secret）。"""
        parser = PinduoduoWebhookParser(settings)
        payload = {"order_sn": "123"}
        body = f'{{"order_sn":"{payload["order_sn"]}"}}'.encode()

        correct_sign = _pdd_webhook_sign(payload, settings.pinduoduo_callback_secret)
        assert parser.verify_signature(body, correct_sign) is True


class TestTaobaoSignature:
    """淘宝签名验证测试。"""

    @pytest.fixture
    def settings(self):
        return Settings(
            keygen_api_url="https://api.update.ttmeow.com",
            keygen_account_id="test_account",
            keygen_token="test",
            keygen_product_id="test",
            database_url="sqlite+aiosqlite:///:memory:",
            sku_pro_1y="sku_pro_1year",
            sku_enterprise_1y="sku_enterprise_1year",
            admin_jwt_secret="test",
            taobao_app_secret="taobao_app_secret",
        )

    def test_invalid_signature_returns_false(self, settings):
        """签名不匹配时返回 False。"""
        parser = TaobaoWebhookParser(settings)
        body = b'{"tid":"123"}'
        invalid_sign = "invalid_sign_here"
        assert parser.verify_signature(body, invalid_sign) is False

    def test_valid_signature_returns_true(self, settings):
        """TOP 标准签名匹配时返回 True。"""
        parser = TaobaoWebhookParser(settings)
        payload = {"tid": "123"}
        body = b'{"tid":"123"}'

        correct_sign = _top_sign(payload, settings.taobao_app_secret, sign_method="md5")
        assert parser.verify_signature(body, correct_sign) is True
