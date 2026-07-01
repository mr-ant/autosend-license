# 淘宝/拼多多自动发码系统 SPEC

> 更新日期：2026-06-25

## 1. 系统概述

### 1.1 目标

实现淘宝/拼多多订单自动发放 Keygen 授权码。用户购买专业版或机构版并付款成功后，系统自动发送授权码；退款后给予 1 个月宽限期，到期自动吊销。

### 1.2 核心需求

- 实时处理订单（< 10 秒）
- 不丢失任何订单（100% 覆盖）
- 仅售专业版、机构版，有效期根据 Keygen Policy 配置的 duration 确定
- 支持续期（同 SKU 延长有效期）
- 支持升级/降级（挂起旧 License，发放新 License）
- 退款后 License 宽限期 1 个月
- 完整的审计日志
- 故障自动恢复

### 1.3 技术栈

- **语言**: Python 3.11+
- **框架**: FastAPI（Webhook 接收）+ APScheduler（定时轮询）
- **数据库**: PostgreSQL（订单和授权码记录）
- **消息队列**: Redis（任务队列，可选）
- **部署**: systemd + Docker

---

## 2. 系统架构

### 2.1 组件图

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   淘宝/拼多多   │     │   自动发码服务   │     │   Keygen API    │
│   (订单平台)    │────▶│   (Python)      │────▶│   (授权管理)    │
└─────────────────┘     └─────────────────┘     └─────────────────┘
                              │
                              ▼
                        ┌─────────────────┐
                        │   PostgreSQL    │
                        │   (订单记录)    │
                        └─────────────────┘
```

### 2.2 数据流

**Webhook 路径（实时）**：

```
订单付款/退款 → 平台 Webhook → FastAPI 接收 → 验证签名 →
查询/创建 Keygen License → 发送授权码给用户 → 记录日志
```

**轮询路径（补漏）**：

```
定时任务（每5分钟）→ 查询未处理订单 + 近30天已完成订单（检查退款）→
处理 License 续期/挂起/创建 → 发送通知 → 记录日志
```

---

## 3. 数据模型

### 3.1 订单表 (orders)

```sql
CREATE TABLE orders (
    id SERIAL PRIMARY KEY,
    platform VARCHAR(20) NOT NULL,          -- taobao/pinduoduo
    order_id VARCHAR(50) NOT NULL,          -- 平台订单号
    buyer_nick VARCHAR(100),                -- 买家昵称
    buyer_phone VARCHAR(20),                -- 买家手机（如有）
    buyer_email VARCHAR(100),               -- 买家邮箱（用户/客服提供）
    product_sku VARCHAR(50) NOT NULL,       -- 商品SKU
    product_name VARCHAR(200),              -- 商品名称
    amount DECIMAL(10,2),                   -- 订单金额
    status VARCHAR(20) DEFAULT 'pending',   -- pending/processing/completed/failed/refunded
    license_id VARCHAR(50),                 -- 当前 Keygen License ID
    license_key VARCHAR(100),               -- 当前授权码
    old_license_key VARCHAR(100),           -- 用户提供的旧 License Key（续期/升级/降级）
    refund_processed_at TIMESTAMP,          -- 退款处理时间
    error_message TEXT,                     -- 错误信息
    retry_count INTEGER DEFAULT 0,          -- 重试次数
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    processed_at TIMESTAMP,
    UNIQUE(platform, order_id)
);
```

### 3.2 策略映射表 (policy_mapping)

```sql
CREATE TABLE policy_mapping (
    id SERIAL PRIMARY KEY,
    platform VARCHAR(20) NOT NULL,
    product_sku VARCHAR(50) NOT NULL,
    policy_id VARCHAR(50) NOT NULL,         -- Keygen Policy ID
    policy_name VARCHAR(100),
    duration INTEGER,                       -- 授权时长（秒），从 Keygen Policy 读取
    max_machines INTEGER,                   -- 默认最大设备数
    created_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(platform, product_sku)
);
```

### 3.3 日志表 (operation_logs)

```sql
CREATE TABLE operation_logs (
    id SERIAL PRIMARY KEY,
    order_id INTEGER REFERENCES orders(id),
    action VARCHAR(50) NOT NULL,            -- webhook_received/license_created/license_extended/
                                            -- license_revoked/license_sent/refund_processed/...
    status VARCHAR(20) NOT NULL,            -- success/failed
    request_data JSONB,                     -- 请求数据
    response_data JSONB,                    -- 响应数据
    error_message TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);
```

---

## 4. API 设计

### 4.1 Webhook 接收端点

**POST /webhook/taobao**

```json
// 淘宝 Webhook 请求体示例
{
  "tid": "20240625001",
  "buyer_nick": "test_user",
  "buyer_message": "续期：XXXX-XXXX-XXXX-XXXX",
  "payment": "29.90",
  "status": "WAIT_SELLER_SEND_GOODS",
  "created": "2024-06-25 10:00:00",
  "sku_properties_name": "专业版-1年",
  "num": 1
}
```

**POST /webhook/pinduoduo**

```json
// 拼多多 Webhook 请求体示例
{
  "order_sn": "20240625001",
  "buyer_nick": "test_user",
  "buyer_message": "",
  "goods_name": "机构版-1年",
  "goods_price": 29900,
  "order_status": 2,
  "created_at": 1719302400,
  "sku_id": "sku_001"
}
```

> 监听事件：订单付款成功、订单退款。

### 4.2 内部 API

**POST /api/auth/login**

- 管理员登录，获取 JWT Token
- 请求体：`{"username": "admin", "password": "xxx"}`
- 响应：`{"access_token": "<jwt>", "token_type": "bearer"}`

**GET /api/orders**

- 查询订单列表
- 支持按状态、平台、时间、SKU 筛选

**GET /api/orders/{order_id}**

- 查询单个订单详情

**POST /api/orders/{order_id}/retry**

- 手动重试失败订单

**GET /api/statistics**

- 统计信息（今日订单数、成功率、退款数等）

**GET /health**
**GET /health/keygen**
**GET /health/database**

- 健康检查

---

## 5. 核心流程

### 5.1 Webhook 处理流程

```python
async def handle_webhook(request):
    # 1. 验证签名
    if not verify_signature(request):
        return {"error": "Invalid signature"}, 401

    # 2. 解析订单数据
    order_data = parse_order(request)

    # 3. 检查是否已处理（幂等性）
    existing = get_order(order_data["platform"], order_data["order_id"])
    if existing and existing.status in ("completed", "refunded"):
        return {"status": "already_processed"}

    # 4. 保存/更新订单
    order = save_or_update_order(order_data)

    # 5. 判断事件类型
    if order_data["event_type"] == "refund":
        return await handle_refund(order)

    # 6. 查找对应策略
    policy = get_policy(order.platform, order.product_sku)
    if not policy:
        mark_order_failed(order, "Policy not found")
        return {"error": "Policy not found"}, 400

    # 7. 判断是续期、升级/降级还是新购
    old_license_key = extract_license_key_from_message(order.buyer_message)

    if old_license_key:
        old_license = validate_license_key(old_license_key)
        if old_license and is_same_sku(old_license, order.product_sku):
            # 续期：延长现有 License 有效期（时长根据 policy.duration 配置）
            license = extend_license(old_license, policy)
        else:
            # 升级/降级：挂起旧 License（设置 suspended=true），创建新 License
            suspend_old_license(old_license)
            license = create_keygen_license(policy, order)
    else:
        # 尝试通过买家身份匹配历史 License
        old_license = find_license_by_buyer(order)
        if old_license and is_same_sku(old_license, order.product_sku):
            license = extend_license(old_license, policy)
        else:
            license = create_keygen_license(policy, order)

    # 8. 发送授权码给用户
    send_license_to_user(order, license)

    # 9. 更新订单状态
    mark_order_completed(order, license)

    return {"status": "success", "license_key": license["key"]}
```

### 5.2 退款处理流程

```python
async def handle_refund(order):
    if not order.license_id:
        return {"status": "no_license_to_revoke"}

    # 1. 计算宽限期到期日：退款日起 1 个月
    grace_period_end = now() + timedelta(days=30)

    # 2. 更新 License 有效期
    update_license_expiry(order.license_id, grace_period_end)

    # 3. 记录退款处理
    order.status = "refunded"
    order.refund_processed_at = now()
    save_order(order)

    # 4. 可选：发送宽限期通知
    send_refund_notice(order, grace_period_end)

    return {"status": "refund_processed", "grace_period_end": grace_period_end}
```

### 5.3 轮询补漏流程

```python
async def poll_unprocessed_orders():
    # 1. 查询未处理订单（创建时间 > 5分钟前）
    unprocessed_orders = get_unprocessed_orders(minutes_ago=5)

    # 2. 查询近30天已完成订单，检查退款状态
    completed_orders = get_completed_orders(days_ago=30)

    orders = unprocessed_orders + completed_orders

    for order in orders:
        # 3. 检查重试次数（仅未处理订单）
        if order.status in ("pending", "processing") and order.retry_count >= 3:
            mark_order_failed(order, "Max retries exceeded")
            continue

        # 4. 轮询平台订单状态
        platform_status = query_platform_order_status(order)

        if platform_status == "refunded":
            await handle_refund(order)
        elif platform_status == "paid" and order.status != "completed":
            await process_paid_order(order)
        else:
            continue
```

---

## 6. Keygen API 集成

Keygen CE 自托管 API 约定：
- 基础路径：`{host}/api/v1/accounts/{account_id}`
- 认证：`Authorization: Bearer {keygen_token}`
- 内容类型：`application/vnd.api+json`
- 使用 httpx 异步客户端

### 6.1 创建 License

```python
async def create_keygen_license(policy, order):
    expiry = datetime.now(timezone.utc) + timedelta(seconds=policy["duration"])
    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{KEYGEN_API_URL}/api/v1/accounts/{KEYGEN_ACCOUNT_ID}/licenses",
            headers={
                "Authorization": f"Bearer {KEYGEN_TOKEN}",
                "Content-Type": "application/vnd.api+json",
                "Accept": "application/vnd.api+json",
            },
            json={
                "data": {
                    "type": "licenses",
                    "attributes": {
                        "name": f"{order.platform}订单 #{order.order_id}",
                        "expiry": expiry.isoformat(),
                        "metadata": {
                            "order_id": order.order_id,
                            "buyer_nick": order.buyer_nick,
                            "platform": order.platform,
                            "product_sku": order.product_sku,
                            "max_machines": policy["max_machines"]
                        }
                    },
                    "relationships": {
                        "policy": {
                            "data": {"type": "policies", "id": policy["policy_id"]}
                        }
                    }
                }
            }
        )
    return response.json()["data"]
```

### 6.2 续期 License

```python
async def extend_license(license, policy):
    # 在现有 expiry 基础上延长 policy.duration 配置的时长
    async with httpx.AsyncClient() as client:
        get_resp = await client.get(
            f"{KEYGEN_API_URL}/api/v1/accounts/{KEYGEN_ACCOUNT_ID}/licenses/{license['id']}",
            headers={"Authorization": f"Bearer {KEYGEN_TOKEN}"}
        )
        current_expiry_str = get_resp.json()["data"]["attributes"].get("expiry")
        current_expiry = datetime.fromisoformat(current_expiry_str) if current_expiry_str else datetime.now(timezone.utc)
        new_expiry = current_expiry + timedelta(seconds=policy["duration"])

        response = await client.patch(
            f"{KEYGEN_API_URL}/api/v1/accounts/{KEYGEN_ACCOUNT_ID}/licenses/{license['id']}",
            headers={
                "Authorization": f"Bearer {KEYGEN_TOKEN}",
                "Content-Type": "application/vnd.api+json",
            },
            json={
                "data": {
                    "type": "licenses",
                    "id": license["id"],
                    "attributes": {
                        "expiry": new_expiry.isoformat()
                    }
                }
            }
        )
    return response.json()["data"]
```

### 6.3 挂起 License（升级/降级）

升级/降级时挂起旧 License（设置 suspended=true），保留审计记录而非物理删除：

```python
async def suspend_old_license(license, reason="upgraded/downgraded"):
    async with httpx.AsyncClient() as client:
        response = await client.patch(
            f"{KEYGEN_API_URL}/api/v1/accounts/{KEYGEN_ACCOUNT_ID}/licenses/{license['id']}",
            headers={
                "Authorization": f"Bearer {KEYGEN_TOKEN}",
                "Content-Type": "application/vnd.api+json",
            },
            json={
                "data": {
                    "type": "licenses",
                    "id": license["id"],
                    "attributes": {
                        "suspended": True,
                        "metadata": {
                            "revoked_reason": reason,
                            "revoked_at": datetime.now(timezone.utc).isoformat(),
                        }
                    }
                }
            }
        )
    return response.status_code == 200
```

### 6.4 更新 License 有效期（退款宽限）

```python
async def update_license_expiry(license_id, new_expiry):
    async with httpx.AsyncClient() as client:
        response = await client.patch(
            f"{KEYGEN_API_URL}/api/v1/accounts/{KEYGEN_ACCOUNT_ID}/licenses/{license_id}",
            headers={
                "Authorization": f"Bearer {KEYGEN_TOKEN}",
                "Content-Type": "application/vnd.api+json",
            },
            json={
                "data": {
                    "type": "licenses",
                    "id": license_id,
                    "attributes": {
                        "expiry": new_expiry.isoformat()
                    }
                }
            }
        )
    return response.json()["data"]
```

### 6.5 验证 License

```python
async def validate_license(license_key):
    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{KEYGEN_API_URL}/api/v1/accounts/{KEYGEN_ACCOUNT_ID}/licenses/actions/validate-key",
            headers={
                "Content-Type": "application/vnd.api+json",
                "Accept": "application/vnd.api+json",
            },
            json={
                "meta": {
                    "key": license_key,
                    "scope": {"product": KEYGEN_PRODUCT_ID}
                }
            }
        )
    meta = response.json().get("meta", {})
    return meta.get("license") if meta.get("valid") else None
```

---

## 7. 消息发送

### 7.1 发送策略

- **默认仅发送一次**，优先使用平台站内信（客服聊天窗口）。
- 站内信发送成功后，不再发送短信/邮件。
- 站内信失败时，若用户/客服提供了手机号或邮箱，再尝试短信或邮件。

### 7.2 淘宝站内信

```python
def send_taobao_message(order, license):
    message = f"""感谢购买！

您的授权码：{license['key']}
有效期至：{license['expiry']}

使用方法：
1. 下载安装 APP
2. 打开 APP → 设置 → 输入授权码
3. 享受完整功能！

如有问题请联系客服。"""

    taobao_api.send_message(order.buyer_nick, message)
```

### 7.3 拼多多站内信

```python
def send_pinduoduo_message(order, license):
    message = f"您的授权码：{license['key']}，有效期至：{license['expiry']}"
    pinduoduo_api.send_message(order.buyer_nick, message)
```

### 7.4 短信（阿里云）

```python
def send_sms(order, license):
    if not order.buyer_phone:
        return False
    message = f"您的授权码：{license['key']}，有效期至：{license['expiry']}"
    aliyun_sms.send(order.buyer_phone, message)
```

### 7.5 邮件

```python
def send_email(order, license):
    if not order.buyer_email:
        return False
    subject = "您的授权码已发放"
    body = f"授权码：{license['key']}<br>有效期至：{license['expiry']}"
    smtp_client.send(order.buyer_email, subject, body)
```

---

## 8. 错误处理

### 8.1 重试策略

| 错误类型 | 重试次数 | 重试间隔 |
| --- | --- | --- |
| 网络超时 | 3次 | 5秒, 10秒, 30秒 |
| API 限流 | 5次 | 60秒 |
| 策略不存在 | 0次 | 立即失败 |
| License 创建失败 | 3次 | 10秒, 30秒, 60秒 |
| 消息发送失败 | 3次 | 5秒, 15秒, 30秒 |
| 退款处理失败 | 3次 | 10秒, 30秒, 60秒 |

### 8.2 告警规则

| 告警条件 | 告警方式 |
| --- | --- |
| 连续 5 个订单失败 | 邮件 + 短信 |
| Webhook 签名验证失败 | 邮件 |
| Keygen API 不可用 | 邮件 + 短信 |
| 消息发送失败率 > 10% | 邮件 |
| 退款处理失败 | 邮件 |

---

## 9. 安全设计

### 9.1 Webhook 签名验证

**淘宝 TOP 标准 MD5 签名**：

```python
import hashlib

def verify_taobao_signature(request):
    sign = request.headers.get("X-Taobao-Sign")
    params = parse_request_params(request)

    # 1. 剔除 sign 与空值参数
    filtered = {k: v for k, v in params.items() if k != "sign" and v is not None and str(v) != ""}
    # 2. 按参数名 ASCII 升序排序
    sorted_items = sorted(filtered.items(), key=lambda x: x[0])
    # 3. 拼接 key+value
    qs = "".join(f"{k}{v}" for k, v in sorted_items)
    # 4. md5(secret + 拼接串 + secret)，转大写
    expected = hashlib.md5(
        f"{TAOBAO_APP_SECRET}{qs}{TAOBAO_APP_SECRET}".encode("utf-8")
    ).hexdigest().upper()

    return hmac.compare_digest(sign, expected)
```

**拼多多 HMAC-SHA256 签名**：

```python
import hashlib
import hmac
from urllib.parse import urlencode, quote

def verify_pinduoduo_signature(request):
    sign = request.headers.get("X-Pdd-Sign")
    payload = json.loads(request.body)

    # 1. 排除 sign 字段
    filtered = {k: v for k, v in payload.items() if k != "sign"}
    # 2. 按 key 字典序排序
    sorted_items = sorted(filtered.items(), key=lambda x: x[0])
    # 3. RFC3986 URL 编码拼接为 key=value&key=value
    qs = urlencode(sorted_items, quote_via=quote)
    # 4. HMAC-SHA256(callback_secret, 拼接串)， lowercase hex
    expected = hmac.new(
        PINDUODUO_CALLBACK_SECRET.encode("utf-8"),
        qs.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(sign, expected)
```

### 9.2 数据加密

- Keygen Token 存储在环境变量，不写入代码
- 数据库密码使用 secrets 管理
- API 通信全部使用 HTTPS

### 9.3 访问控制

- Webhook 端点只接受平台 IP
- 管理 API 需要 JWT 认证
- 数据库只允许内网访问

---

## 10. 部署方案

### 10.1 目录结构

```
/opt/keygen-taobao/
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI 应用
│   ├── config.py            # 配置管理
│   ├── models.py            # 数据模型
│   ├── database.py          # 数据库连接
│   ├── api/
│   │   ├── webhook.py       # Webhook 端点
│   │   └── admin.py         # 管理 API（含登录认证）
│   ├── services/
│   │   ├── keygen.py        # Keygen API 异步客户端
│   │   ├── taobao.py        # 淘宝 Webhook 解析
│   │   ├── taobao_api.py    # 淘宝开放平台 API
│   │   ├── pinduoduo.py     # 拼多多 Webhook 解析
│   │   ├── pinduoduo_api.py # 拼多多开放平台 API
│   │   ├── platform.py      # 平台订单状态查询
│   │   ├── token_store.py   # Token 持久化存储
│   │   ├── notification.py  # 消息发送
│   │   └── order.py         # 订单处理逻辑
│   ├── tasks/
│   │   └── scheduler.py     # 定时任务
│   └── utils/
│       ├── signature.py     # 签名验证导出
│       ├── security.py      # 安全工具
│       ├── sms.py           # 短信发送
│       ├── alerting.py      # 告警服务
│       └── logger.py        # 日志工具
├── migrations/              # 数据库迁移
├── scripts/seed_policies.py # SKU 策略初始化
├── tests/                   # 测试
├── docker-compose.yml       # Docker 部署
├── .env                     # 环境变量
├── .env.example             # 环境变量模板
├── pyproject.toml           # 项目配置
└── README.md
```

### 10.2 环境变量

```bash
# Keygen
KEYGEN_API_URL=https://api.update.ttmeow.com
KEYGEN_ACCOUNT_ID=your_account_id_here
KEYGEN_TOKEN=***
KEYGEN_PRODUCT_ID=myapp-pro

# PostgreSQL
DATABASE_URL=postgresql://user:***@localhost/keygen_taobao

# Redis
REDIS_URL=redis://localhost:***@example.com

# SKU 映射
SKU_PRO_1Y=sku_pro_1year
SKU_ENTERPRISE_1Y=sku_enterprise_1year

# 淘宝/拼多多 API
TAOBAO_APP_KEY=***
TAOBAO_APP_SECRET=***
TAOBAO_CALLBACK_SECRET=***
PINDUODUO_CLIENT_ID=***
PINDUODUO_CLIENT_SECRET=***
PINDUODUO_CALLBACK_SECRET=***

# 阿里云短信
ALIYUN_ACCESS_KEY_ID=***
ALIYUN_ACCESS_KEY_SECRET=***
ALIYUN_SMS_SIGN_NAME=***
ALIYUN_SMS_TEMPLATE_CODE=***

# SMTP
SMTP_HOST=smtp.example.com
SMTP_USER=xxx
SMTP_PASS=xxx

# 管理 API JWT
ADMIN_JWT_SECRET=***
ADMIN_USERNAME=admin
ADMIN_PASSWORD=change_me
```

### 10.3 systemd 服务

```ini
[Unit]
Description=Keygen Taobao Auto License Service
After=network.target postgresql.service redis.service

[Service]
Type=exec
User=keygen
Group=keygen
WorkingDirectory=/opt/keygen-taobao
Environment="PATH=/opt/keygen-taobao/venv/bin"
ExecStart=/opt/keygen-taobao/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

---

## 11. 监控和运维

### 11.1 健康检查

```bash
# 检查服务状态
curl http://localhost:8000/health

# 检查 Keygen 连接
curl http://localhost:8000/health/keygen

# 检查数据库连接
curl http://localhost:8000/health/database
```

### 11.2 日志查看

```bash
# 实时日志
journalctl -u keygen-taobao -f

# 错误日志
journalctl -u keygen-taobao -p err

# 查询特定订单
grep "order_id=20240625001" /var/log/keygen-taobao/app.log
```

### 11.3 数据库维护

```bash
# 清理 90 天前的日志
psql -c "DELETE FROM operation_logs WHERE created_at < NOW() - INTERVAL '90 days';"

# 统计今日订单
psql -c "SELECT status, COUNT(*) FROM orders WHERE created_at::date = CURRENT_DATE GROUP BY status;"
```

---

## 12. 测试策略

### 12.1 单元测试

- 签名验证
- 订单解析
- License Key 提取（从买家留言）
- License 创建/续期/删除
- 消息格式化

### 12.2 集成测试

- Webhook 端到端流程
- Keygen API 集成
- 数据库操作
- 退款处理流程

### 12.3 压力测试

- 并发 Webhook 处理
- 批量轮询性能

---

## 13. 部署步骤

### 13.1 准备环境

```bash
# 创建目录
sudo mkdir -p /opt/keygen-taobao
sudo chown keygen:keygen /opt/keygen-taobao

# 克隆代码
cd /opt/keygen-taobao
git clone https://github.com/your-repo/keygen-taobao.git .

# 创建虚拟环境
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 13.2 配置

```bash
# 复制配置模板
cp .env.example .env

# 编辑配置
vim .env

# 初始化数据库
python -m app.migrations upgrade
```

### 13.3 启动服务

```bash
# 安装 systemd 服务
sudo cp keygen-taobao.service /etc/systemd/system/
sudo systemctl daemon-reload

# 启动服务
sudo systemctl enable keygen-taobao
sudo systemctl start keygen-taobao

# 检查状态
sudo systemctl status keygen-taobao
```

### 13.4 配置 Webhook

**淘宝**：

1. 登录淘宝开放平台
2. 进入应用管理 → 消息推送
3. 填写 Webhook URL: `https://your-domain.com/webhook/taobao`
4. 选择事件：订单付款、订单退款

**拼多多**：

1. 登录拼多多开放平台
2. 进入应用管理 → 消息服务
3. 填写 Webhook URL: `https://your-domain.com/webhook/pinduoduo`
4. 选择事件：订单付款、订单退款

---

## 14. 风险和缓解

| 风险 | 影响 | 缓解措施 |
| --- | --- | --- |
| Webhook 丢失 | 订单遗漏 | 轮询补漏（每5分钟） |
| Keygen API 故障 | 无法创建 License | 重试机制 + 告警 |
| 消息发送失败 | 用户收不到授权码 | 重试 + 短信/邮件备用 |
| 数据库故障 | 数据丢失 | 定期备份 + 主从复制 |
| 平台 API 变更 | 集成失败 | 监控 + 快速修复 |
| 退款未及时处理 | License 超期可用 | Webhook + 轮询双保险 |

---

## 15. 里程碑

| 阶段 | 时间 | 交付物 |
| --- | --- | --- |
| M1: 基础框架 | 第1周 | 数据库、API 框架、Keygen 集成 |
| M2: Webhook 集成 | 第2周 | 淘宝/拼多多 Webhook 处理 |
| M3: 消息发送 | 第3周 | 授权码发送功能 |
| M4: 监控告警 | 第4周 | 日志、告警、健康检查 |
| M5: 测试上线 | 第5周 | 测试、部署、文档 |

---

## 附录

### A. 淘宝 Webhook 文档

[https://open.taobao.com/doc.htm?docId=101617&docType=1](https://open.taobao.com/doc.htm?docId=101617&docType=1)

### B. 拼多多 Webhook 文档

[https://open.pinduoduo.com/application/document/browse?idStr=3D5B6437A4F78CF4](https://open.pinduoduo.com/application/document/browse?idStr=3D5B6437A4F78CF4)

### C. Keygen API 文档

[https://keygen.sh/docs/api/](https://keygen.sh/docs/api/)

### D. 示例代码

[https://github.com/your-repo/keygen-taobao](https://github.com/your-repo/keygen-taobao)
