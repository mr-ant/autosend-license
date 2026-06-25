"""Webhook 解析器单元测试。"""

from app.services.pinduoduo import PinduoduoWebhookParser
from app.services.taobao import TaobaoWebhookParser, extract_license_key


class TestTaobaoWebhookParser:
    """淘宝 Webhook 解析测试。"""

    def test_parse_paid_order(self):
        parser = TaobaoWebhookParser()
        payload = {
            "tid": "20240625001",
            "buyer_nick": "test_user",
            "buyer_message": "续期：AAAA-AAAA-AAAA-AAAA",
            "payment": "29.90",
            "status": "WAIT_SELLER_SEND_GOODS",
            "created": "2024-06-25 10:00:00",
            "sku_properties_name": "专业版-1年",
            "num": 1,
        }
        result = parser.parse(payload)

        assert result["platform"] == "taobao"
        assert result["order_id"] == "20240625001"
        assert result["buyer_nick"] == "test_user"
        assert result["event_type"] == "paid"

    def test_parse_refund_order(self):
        parser = TaobaoWebhookParser()
        payload = {
            "tid": "20240625002",
            "status": "TRADE_CLOSED",
        }
        result = parser.parse(payload)

        assert result["event_type"] == "refund"


class TestPinduoduoWebhookParser:
    """拼多多 Webhook 解析测试。"""

    def test_parse_paid_order(self):
        parser = PinduoduoWebhookParser()
        payload = {
            "order_sn": "20240625001",
            "buyer_nick": "test_user",
            "goods_name": "机构版-1年",
            "goods_price": 29900,
            "order_status": 1,
            "created_at": 1719302400,
            "sku_id": "sku_001",
        }
        result = parser.parse(payload)

        assert result["platform"] == "pinduoduo"
        assert result["order_id"] == "20240625001"
        assert result["amount"] == 299.0
        assert result["event_type"] == "paid"


class TestExtractLicenseKey:
    """License Key 提取测试。"""

    def test_extract_from_message(self):
        text = "请续期我的授权码：ABCD-1234-EFGH-5678"
        assert extract_license_key(text) == "ABCD-1234-EFGH-5678"

    def test_not_found(self):
        assert extract_license_key("没有授权码") is None
