"""第三方平台 token 持久化存储。"""

from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PlatformToken


class TokenStore:
    """基于数据库的 access_token / refresh_token 持久化存储。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def load(self, platform: str, token_type: str) -> Optional[str]:
        """从数据库加载指定平台的 token。"""
        result = await self.db.execute(
            select(PlatformToken).where(
                PlatformToken.platform == platform,
                PlatformToken.token_type == token_type,
            )
        )
        record = result.scalar_one_or_none()
        return record.token_value if record else None

    async def save(
        self,
        platform: str,
        token_type: str,
        token_value: str,
        autocommit: bool = True,
    ) -> None:
        """保存或更新指定平台的 token。

        Args:
            autocommit: 是否自动commit。设为False时由调用方控制事务边界。
        """
        result = await self.db.execute(
            select(PlatformToken).where(
                PlatformToken.platform == platform,
                PlatformToken.token_type == token_type,
            )
        )
        record = result.scalar_one_or_none()
        if record:
            record.token_value = token_value
        else:
            self.db.add(
                PlatformToken(
                    platform=platform,
                    token_type=token_type,
                    token_value=token_value,
                )
            )
        if autocommit:
            try:
                await self.db.commit()
            except Exception:
                await self.db.rollback()
                raise
