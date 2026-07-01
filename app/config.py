"""应用配置管理。"""

from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置，所有敏感信息均从环境变量读取。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 应用
    app_env: str = "development"
    log_level: str = "INFO"

    # Keygen
    keygen_api_url: str
    keygen_account_id: str
    keygen_token: str
    keygen_product_id: str

    # 数据库
    database_url: str

    # SKU 映射
    sku_pro_1y: str
    sku_enterprise_1y: str

    # 淘宝
    taobao_app_key: Optional[str] = None
    taobao_app_secret: Optional[str] = None
    taobao_callback_secret: Optional[str] = None
    taobao_access_token: Optional[str] = None
    taobao_refresh_token: Optional[str] = None

    # 拼多多
    pinduoduo_client_id: Optional[str] = None
    pinduoduo_client_secret: Optional[str] = None
    pinduoduo_callback_secret: Optional[str] = None
    pinduoduo_access_token: Optional[str] = None
    pinduoduo_refresh_token: Optional[str] = None

    # 阿里云短信
    aliyun_access_key_id: Optional[str] = None
    aliyun_access_key_secret: Optional[str] = None
    aliyun_sms_sign_name: Optional[str] = None
    aliyun_sms_template_code: Optional[str] = None

    # SMTP
    smtp_host: Optional[str] = None
    smtp_port: int = 587
    smtp_user: Optional[str] = None
    smtp_pass: Optional[str] = None
    smtp_from: Optional[str] = None

    # 管理后台
    admin_jwt_secret: str
    admin_username: str = "admin"
    admin_password: str = "change_me"
    admin_token_ttl_hours: int = 24

    # Webhook 安全
    webhook_allowed_ips: Optional[str] = None

    # 限流（单进程内存实现，多 worker 部署时请在反向代理层统一限流）
    admin_rate_limit_window: int = 60
    admin_rate_limit_max_requests: int = 100
    webhook_rate_limit_window: int = 60
    webhook_rate_limit_max: int = 200

    # 告警通知
    alert_email_recipients: Optional[str] = None
    alert_sms_recipients: Optional[str] = None

    @property
    def sku_policy_map(self) -> dict[str, str]:
        """SKU 到版本名称的映射。"""
        return {
            self.sku_pro_1y: "pro",
            self.sku_enterprise_1y: "enterprise",
        }

    @property
    def webhook_allowed_ip_list(self) -> list[str]:
        """解析 Webhook IP 白名单。"""
        if not self.webhook_allowed_ips:
            return []
        return [ip.strip() for ip in self.webhook_allowed_ips.split(",") if ip.strip()]

    @property
    def alert_email_recipient_list(self) -> list[str]:
        """解析告警邮件收件人。"""
        if not self.alert_email_recipients:
            return []
        return [
            email.strip()
            for email in self.alert_email_recipients.split(",")
            if email.strip()
        ]

    @property
    def alert_sms_recipient_list(self) -> list[str]:
        """解析告警短信收件人。"""
        if not self.alert_sms_recipients:
            return []
        return [
            phone.strip()
            for phone in self.alert_sms_recipients.split(",")
            if phone.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    """获取配置单例。"""
    return Settings()  # type: ignore[call-arg]
