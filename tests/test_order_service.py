"""订单服务单元测试。"""

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.models import Base, Order, OrderStatus, PolicyMapping
from app.services.order import OrderService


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
        keygen_product_token="test",
        keygen_product_id="test",
        database_url="sqlite+aiosqlite:///:memory:",
        sku_pro_1y="sku_pro_1year",
        sku_enterprise_1y="sku_enterprise_1year",
        admin_jwt_secret="test",
    )


@pytest_asyncio.fixture
async def policy_mapping(db):
    mapping = PolicyMapping(
        platform="taobao",
        product_sku="sku_pro_1year",
        policy_id="policy_123",
        policy_name="专业版1年",
        duration=365 * 24 * 60 * 60,
        max_machines=2,
    )
    db.add(mapping)
    await db.commit()
    return mapping


class TestOrderService:
    """订单服务测试。"""

    async def test_get_or_create_order(self, db, settings):
        service = OrderService(db, settings=settings)
        order_data = {
            "platform": "taobao",
            "order_id": "20240625001",
            "buyer_nick": "user1",
            "product_sku": "sku_pro_1year",
        }
        order = await service.get_or_create_order(order_data)
        assert order.platform == "taobao"
        assert order.order_id == "20240625001"
        assert order.status == OrderStatus.PENDING.value

    async def test_find_historical_order(self, db, settings, policy_mapping):
        service = OrderService(db, settings=settings)

        old_order = Order(
            platform="taobao",
            order_id="OLD001",
            buyer_nick="user1",
            product_sku="sku_pro_1year",
            status=OrderStatus.COMPLETED.value,
            license_id="lic_old",
            license_key="OLD-OLD-OLD-OLD",
        )
        db.add(old_order)
        await db.commit()

        new_order_data = {
            "platform": "taobao",
            "order_id": "20240625002",
            "buyer_nick": "user1",
            "product_sku": "sku_pro_1year",
        }
        new_order = await service.get_or_create_order(new_order_data)
        historical = await service._find_historical_order(new_order)

        assert historical is not None
        assert historical.order_id == "OLD001"
