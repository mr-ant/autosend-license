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
    keygen_product_token: str
    keygen_product_id: str

    # 数据库
    database_url: str

    # Redis
    redis_url: Optional[str] = None

    # SKU 映射
    sku_pro_1y: str
    sku_enterprise_1y: str

    # 淘宝
    taobao_app_key: Optional[str] = None
    taobao_app_secret: Optional[str] = None

    # 拼多多
    pinduoduo_client_id: Optional[str] = None
    pinduoduo_client_secret: Optional[str] = None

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

    @property
    def sku_policy_map(self) -> dict[str, str]:
        """SKU 到版本名称的映射。"""
        return {
            self.sku_pro_1y: "pro",
            self.sku_enterprise_1y: "enterprise",
        }


@lru_cache
def get_settings() -> Settings:
    """获取配置单例。"""
    return Settings()  # type: ignore[call-arg]
