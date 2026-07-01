# 淘宝/拼多多自动发码系统

基于 [Keygen CE](https://keygen.sh/docs/self-hosting/) 的自动授权码发放服务。接收淘宝、拼多多订单 Webhook，自动创建/续期/升级 License，并通过站内信、短信、邮件将授权码发送给买家。

## 功能特性

- **双平台接入**：支持淘宝、拼多多订单 Webhook
- **自动发码**：付款后自动创建 License，退款后自动设置宽限期
- **续期/升级**：用户提交旧授权码时自动续期或升级
- **多渠道通知**：优先站内信，失败后自动降级到短信、邮件
- **轮询补漏**：定时查询平台真实订单状态，处理漏单与退款
- **管理后台**：JWT 认证的订单查询、统计、重试接口
- **告警服务**：连续订单失败时发送邮件/短信告警

## 技术栈

- Python 3.11+
- FastAPI + Uvicorn
- SQLAlchemy 2.0（异步）+ Alembic
- Keygen CE
- httpx / python-jose / apscheduler

## 目录结构

```
app/
├── api/
│   ├── admin.py          # 管理后台 API（含登录认证）
│   └── webhook.py        # 淘宝/拼多多 Webhook 入口
├── services/
│   ├── keygen.py         # Keygen CE API 异步客户端
│   ├── notification.py   # 通知服务（站内信/短信/邮件）
│   ├── order.py          # 订单处理核心逻辑
│   ├── platform.py       # 平台订单状态查询
│   ├── pinduoduo.py      # 拼多多 Webhook 解析
│   ├── pinduoduo_api.py  # 拼多多开放平台 API 客户端
│   ├── taobao.py         # 淘宝 Webhook 解析
│   ├── taobao_api.py     # 淘宝开放平台 API 客户端
│   └── token_store.py    # 平台 Token 持久化存储
├── tasks/
│   └── scheduler.py      # 定时轮询补漏任务
├── utils/
│   ├── alerting.py       # 告警服务
│   ├── logger.py         # 日志配置
│   ├── security.py       # 安全工具（常量时间比较等）
│   ├── signature.py      # 签名验证模块导出
│   └── sms.py            # 阿里云短信发送
├── config.py             # 应用配置
├── database.py           # 数据库连接
├── main.py               # FastAPI 入口
└── models.py             # SQLAlchemy 模型

migrations/               # Alembic 迁移脚本
scripts/seed_policies.py  # SKU 策略初始化脚本
tests/                    # 测试用例
```

## 快速开始

### 环境要求

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) 包管理器
- PostgreSQL（生产环境）或 SQLite（测试环境）
- Redis（可选）

### 安装依赖

```bash
uv sync --extra test
```

### 配置环境变量

复制示例配置文件：

```bash
cp .env.example .env
```

编辑 `.env`，至少配置以下必填项：

| 配置项 | 说明 |
|--------|------|
| `KEYGEN_API_URL` | Keygen CE 实例地址 |
| `KEYGEN_ACCOUNT_ID` | Keygen 账户 ID |
| `KEYGEN_TOKEN` | Keygen API Token |
| `KEYGEN_PRODUCT_ID` | Keygen 产品 ID |
| `DATABASE_URL` | 数据库连接地址，如 `postgresql+asyncpg://user:password@localhost:5432/keygen_taobao` |
| `SKU_PRO_1Y` | 专业版 1 年 SKU |
| `SKU_ENTERPRISE_1Y` | 企业版 1 年 SKU |
| `ADMIN_JWT_SECRET` | 管理后台 JWT 密钥 |
| `ADMIN_USERNAME` | 管理后台用户名 |
| `ADMIN_PASSWORD` | 管理后台密码（支持明文或 bcrypt 哈希） |

通知与平台接入为可选项，不配置时对应功能自动关闭：

| 配置项 | 说明 |
|--------|------|
| `TAOBAO_APP_KEY` / `TAOBAO_APP_SECRET` | 淘宝开放平台凭证 |
| `PINDUODUO_CLIENT_ID` / `PINDUODUO_CLIENT_SECRET` | 拼多多开放平台凭证 |
| `ALIYUN_ACCESS_KEY_ID` / `ALIYUN_ACCESS_KEY_SECRET` | 阿里云短信凭证 |
| `ALIYUN_SMS_SIGN_NAME` / `ALIYUN_SMS_TEMPLATE_CODE` | 短信签名与模板 |
| `SMTP_HOST` / `SMTP_USER` / `SMTP_PASS` / `SMTP_FROM` | SMTP 邮件发送凭证 |

### 数据库迁移

```bash
uv run alembic upgrade head
```

### 初始化 SKU 策略

在 Keygen CE 中创建对应 Policy 后，运行脚本写入策略映射：

```bash
uv run python scripts/seed_policies.py
```

### 启动服务

```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

服务启动后访问：

- API 文档：`http://localhost:8000/docs`
- 健康检查：`http://localhost:8000/health`

## Docker 部署

使用 docker-compose 一键启动应用、PostgreSQL 和 Redis：

```bash
docker-compose up -d
```

首次启动后执行迁移：

```bash
docker-compose exec app uv run alembic upgrade head
```

### 生产部署注意事项

#### 多进程与限流

应用当前使用进程内存实现请求限流（管理后台与 Webhook 接口），相关参数可通过环境变量调整：

| 配置项 | 说明 | 默认值 |
|--------|------|--------|
| `ADMIN_RATE_LIMIT_WINDOW` | 管理后台限流时间窗口（秒） | 60 |
| `ADMIN_RATE_LIMIT_MAX_REQUESTS` | 管理后台窗口内最大请求数 | 100 |
| `WEBHOOK_RATE_LIMIT_WINDOW` | Webhook 限流时间窗口（秒） | 60 |
| `WEBHOOK_RATE_LIMIT_MAX` | Webhook 窗口内最大请求数 | 200 |

**注意**：进程内存限流仅在单 worker 场景下准确。若使用 Uvicorn 多 worker（`--workers N`）或多实例部署，每个进程拥有独立的计数器，实际限流阈值会被放大。生产环境建议在反向代理（如 Nginx `limit_req`、Caddy `rate_limit`）或 API 网关层统一限流，或接入 Redis 等共享存储。

## 测试

```bash
# 运行全部测试
uv run --extra test pytest -v

# 运行指定测试文件
uv run --extra test pytest tests/test_admin_auth.py -v
```

## 代码质量

```bash
# 格式检查与自动格式化
uv run ruff check app tests
uv run ruff format app tests

# 类型检查
uv run --with mypy mypy app tests
```

## API 说明

### Webhook

#### 淘宝 Webhook

```http
POST /webhook/taobao
Headers:
  X-Taobao-Sign: <签名>
  X-Taobao-Timestamp: <时间戳>
Body: <淘宝订单 JSON>
```

签名算法：TOP 标准 MD5 签名（剔除 sign 与空值参数，按参数名 ASCII 升序排序，拼接 key+value，对 `app_secret + 拼接串 + app_secret` 做 MD5 后转大写）

#### 拼多多 Webhook

```http
POST /webhook/pinduoduo
Headers:
  X-Pdd-Sign: <签名>
Body: <拼多多订单 JSON>
```

签名算法：HMAC-SHA256（排除 sign 字段，按 key 字典序排序，RFC3986 URL 编码拼接为 key=value&key=value，使用 callback_secret 做 HMAC-SHA256 小写 hex）

### 管理后台

首先通过登录接口获取 JWT Token：

```http
POST /api/auth/login
Content-Type: application/json

{
  "username": "admin",
  "password": "your_password"
}
```

响应：
```json
{
  "access_token": "<jwt_token>",
  "token_type": "bearer"
}
```

> 管理员密码支持明文或 bcrypt 哈希格式。生成 bcrypt 哈希：
> ```bash
> uv run python -c "from app.api.admin import _hash_password; print(_hash_password('your_password'))"
> ```

所有管理接口都需要 JWT Bearer Token：

```http
GET /api/orders
Authorization: Bearer <jwt_token>
```

主要接口：

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/auth/login` | 管理员登录，获取 JWT |
| GET | `/api/orders` | 查询订单列表 |
| GET | `/api/orders/{order_id}` | 查询订单详情 |
| POST | `/api/orders/{order_id}/retry` | 手动重试订单 |
| GET | `/api/statistics` | 按日期统计订单 |
| GET | `/api/logs` | 查询操作日志 |

### 健康检查

```http
GET /health
GET /health/database
GET /health/keygen
```

## 通知渠道说明

授权码发放后按以下优先级通知买家：

1. **站内信**：淘宝/拼多多站内信（需配置开放平台凭证）
2. **短信**：阿里云短信（需配置短信凭证与买家手机号）
3. **邮件**：SMTP 邮件（需配置 SMTP 与买家邮箱）

买家邮箱支持从订单留言中自动提取。

## 许可证

MIT License
