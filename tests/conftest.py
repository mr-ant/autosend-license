"""测试共享 fixture。"""

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.models import Base


@pytest_asyncio.fixture
async def db():
    """内存数据库会话。"""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        yield session

    await engine.dispose()


@pytest.fixture
def settings():
    return Settings(
        keygen_api_url="https://api.update.ttmeow.com",
        keygen_account_id="test_account",
        keygen_token="test",
        keygen_product_id="test",
        database_url="sqlite+aiosqlite:///:memory:",
        sku_pro_1y="sku_pro_1year",
        sku_enterprise_1y="sku_enterprise_1year",
        admin_jwt_secret="test",
    )
