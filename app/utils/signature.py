"""Webhook 签名验证工具。"""

from app.services.pinduoduo import PinduoduoWebhookParser
from app.services.taobao import TaobaoWebhookParser

__all__ = ["TaobaoWebhookParser", "PinduoduoWebhookParser"]
