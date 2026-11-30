# Pingce 评测平台

Pingce 是一个面向 AI 应用的数据、评测、门禁与报告平台，包含：

- **Backend**：FastAPI REST API、MCP Streamable HTTP 服务、MySQL/Redis、Celery 队列、评测/门禁/报告/接入/检索/功能测试模块
- **Frontend**：Vue 3 + TypeScript + Vite + Element Plus + Pinia + vue-i18n
- **Deploy**：Docker Compose、Alembic 迁移、Prometheus/Grafana/Tempo/OTLP
- **Specs**：`specs/` 下的 18 个规格与 173 个任务

## 快速开始

- 5 分钟上手：[`QUICKSTART.md`](./QUICKSTART.md)
- 完整本地启动/端口/排错：[`docs/runbooks/local-startup.md`](./docs/runbooks/local-startup.md)
- 详细使用手册：[`docs/user-guide.md`](./docs/user-guide.md)

最短路径：

```powershell
# 1. 启动 MySQL / Redis / 迁移 / API / MCP
docker compose -f deploy/compose.yaml up -d --build

# 2. 创建租户和 API Key
cd backend
$env:PINGCE_ENV = "dev"
$env:PINGCE_DATABASE_URL = "mysql+pymysql://root:change-me-root@127.0.0.1:13306/pingce?charset=utf8mb4"
python ..\scripts\bootstrap_platform.py `
  --dsn $env:PINGCE_DATABASE_URL `
  --tenant-name Demo --tenant-slug demo `
  --key-name local-admin --pepper change-me-pepper

# 3. 写入演示项目/数据集
python ..\scripts\seed_demo.py --tenant-id <TENANT_ID>

# 4. 运行一次真实评测（写入 DB，MCP/报告可读）
python ..\scripts\run_evaluation.py `
  --tenant-id <TENANT_ID> `
  --dataset-id <DATASET_ID> `
  --dataset-version 1 `
  --adapter echo

# 5. 前端
cd ..\frontend
npm install
npm run gen:api
npm run dev
```

登录：http://localhost:5173，API Key 为 bootstrap 输出的 `pk_dev_...`。

## 服务与端口

| 服务 | 默认地址 | 说明 |
|---|---|---|
| Frontend | http://localhost:5173 | Vite dev server |
| REST API | http://localhost:8000 | OpenAPI: `/docs` |
| MCP | http://localhost:8765/mcp | Streamable HTTP |
| MySQL | 127.0.0.1:13306 | 数据目录在 `.local/` |
| Redis | 127.0.0.1:16379 | 队列/限流 |
| Grafana | http://localhost:3000 | 可选 observability overlay |
| Prometheus | http://localhost:9090 | 可选 observability overlay |

端口冲突时复制 `deploy/.env.example` 为 `deploy/.env` 并修改。

## 文档索引

| 文档 | 内容 |
|---|---|
| [`QUICKSTART.md`](./QUICKSTART.md) | 5 分钟登录、建数据、调 API、接 MCP |
| [`docs/user-guide.md`](./docs/user-guide.md) | 页面、API、MCP、工作流与限制 |
| [`docs/runbooks/local-startup.md`](./docs/runbooks/local-startup.md) | 启动、端口、完全本地模式 |
| [`docs/runbooks/observability.md`](./docs/runbooks/observability.md) | OTLP / Prometheus / Grafana |
| [`docs/runbooks/provider-secrets.md`](./docs/runbooks/provider-secrets.md) | Provider `secret_ref` 配置 |
| [`docs/runbooks/mcp-services-factory.md`](./docs/runbooks/mcp-services-factory.md) | MCP 只读服务工厂 |
| [`docs/planning/task-index.md`](./docs/planning/task-index.md) | 173 个任务状态 |
| [`specs/README.md`](./specs/README.md) | 18 个规格索引 |

## 仓库结构

```text
backend/    FastAPI、MCP、SQLAlchemy、Alembic、测试
frontend/   Vue 3 + Vite + Element Plus
deploy/     compose、Prometheus、Grafana、Tempo、OTel Collector
docs/       架构、ADR、任务卡、Runbook
specs/      18 个功能规格与契约
scripts/    bootstrap、seed、provider 配置、快照生成
```

## 验证

```powershell
cd backend
python -m pytest -q
python -m ruff check app tests
python -m mypy app
lint-imports
```

```powershell
cd frontend
npm run typecheck
npm test
npm run build
```

## 安全

- 不要提交真实 `.env`、API Key、Provider 密钥；只使用 `secret://env/...` 或 `secret://file/...` 引用。
- 生产环境必须替换 `change-me-*` 默认值，并配置 TLS、API Key pepper、CSP 与审计账号。
- 前端 API Key 只保存在 `sessionStorage`，不会写入 URL 或 localStorage。
