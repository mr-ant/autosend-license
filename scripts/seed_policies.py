"""初始化 SKU 与 Keygen Policy 映射数据。

用法：
    python scripts/seed_policies.py

需要先在 .env 中配置 DATABASE_URL 与 SKU 映射。
"""

import asyncio

from sqlalchemy import select

from app.config import get_settings
from app.database import AsyncSessionLocal
from app.models import PolicyMapping

ONE_YEAR_SECONDS = 365 * 24 * 60 * 60


async def seed() -> None:
    """写入默认策略映射。"""
    settings = get_settings()

    default_policies = [
        {
            "platform": "taobao",
            "product_sku": settings.sku_pro_1y,
            "policy_name": "淘宝专业版1年",
            "duration": ONE_YEAR_SECONDS,
            "max_machines": 2,
        },
        {
            "platform": "taobao",
            "product_sku": settings.sku_enterprise_1y,
            "policy_name": "淘宝机构版1年",
            "duration": ONE_YEAR_SECONDS,
            "max_machines": 10,
        },
        {
            "platform": "pinduoduo",
            "product_sku": settings.sku_pro_1y,
            "policy_name": "拼多多专业版1年",
            "duration": ONE_YEAR_SECONDS,
            "max_machines": 2,
        },
        {
            "platform": "pinduoduo",
            "product_sku": settings.sku_enterprise_1y,
            "policy_name": "拼多多机构版1年",
            "duration": ONE_YEAR_SECONDS,
            "max_machines": 10,
        },
    ]

    async with AsyncSessionLocal() as db:
        for item in default_policies:
            exists = await db.scalar(
                select(PolicyMapping).where(
                    PolicyMapping.platform == item["platform"],
                    PolicyMapping.product_sku == item["product_sku"],
                )
            )
            if exists:
                print(
                    f"已存在: {item['platform']} / {item['product_sku']}, "
                    f"跳过。如需更新请直接修改数据库。"
                )
                continue

            print(f"请输入 {item['policy_name']} 的 Keygen Policy ID: ", end="")
            policy_id = input().strip()
            if not policy_id:
                print(f"跳过 {item['policy_name']}（未提供 Policy ID）")
                continue

            mapping = PolicyMapping(
                platform=item["platform"],
                product_sku=item["product_sku"],
                policy_id=policy_id,
                policy_name=item["policy_name"],
                duration=item["duration"],
                max_machines=item["max_machines"],
            )
            db.add(mapping)
            print(f"已添加: {item['policy_name']} -> {policy_id}")

        await db.commit()
        print("策略映射初始化完成。")


if __name__ == "__main__":
    asyncio.run(seed())
