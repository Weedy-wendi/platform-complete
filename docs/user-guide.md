# Pingce 使用手册

本文面向已经启动平台的使用者，覆盖 Web、REST API、MCP 三条入口。

- 快速上手：[`../QUICKSTART.md`](../QUICKSTART.md)
- 启动/端口/排错：[`runbooks/local-startup.md`](./runbooks/local-startup.md)

---

## 1. 登录与租户

Web 登录使用 API Key（`pk_dev_...`），租户由 Key 解析：

1. 打开 http://localhost:5173/login
2. 填写 API Key
3. 租户可留空
4. Key 只保存在 `sessionStorage`，不会写入 URL/localStorage

API 请求统一使用：

```http
Authorization: Bearer pk_dev_...
```

---

## 2. 数据管理

### 2.1 项目

```powershell
$base = "http://127.0.0.1:8000"
$h = @{ Authorization = "Bearer pk_dev_..." }

# 列表（cursor/limit）
Invoke-RestMethod -Headers $h "$base/v1/projects?limit=20"

# 创建
Invoke-RestMethod -Method Post -Headers $h -ContentType "application/json" `
  -Body '{"name":"My Project","description":"demo"}' `
  "$base/v1/projects"

# 详情 / 更新 / 删除
Invoke-RestMethod -Headers $h "$base/v1/projects/<PROJECT_ID>"
```

### 2.2 数据集

```powershell
$projects = Invoke-RestMethod -Headers $h "$base/v1/projects"
$projectId = $projects.items[0].id

Invoke-RestMethod -Method Post -Headers $h -ContentType "application/json" `
  -Body "{`"project_id`":`"$projectId`",`"name`":`"My Dataset`",`"tags`":[`"demo`"]}" `
  "$base/v1/datasets"

Invoke-RestMethod -Headers $h "$base/v1/datasets?project_id=$projectId"
```

### 2.3 版本与样本

版本发布要求 `content_hash` 与规范化内容哈希一致。最简单的方式是使用 seed 脚本（直接调用 catalog service，自动计算哈希、去重、校验 Schema）：

```powershell
cd backend
$env:PINGCE_DATABASE_URL = "mysql+pymysql://root:change-me-root@127.0.0.1:13306/pingce?charset=utf8mb4"
python ..\scripts\seed_demo.py --tenant-id <TENANT_ID>
```

查看 Schema/样本：

```powershell
Invoke-RestMethod -Headers $h "$base/v1/datasets/<DATASET_ID>/versions/1/samples?limit=20"
```

Web：`/datasets` → 数据集详情，可查看 Schema 表和脱敏样本。

---

## 3. 评测配置

Web：`/evaluators` 提供 Evaluator / Suite / Target 三个标签页，可创建/编辑；`/suites` 直接打开 Suite 标签页。

API：

```powershell
# 评分器
Invoke-RestMethod -Method Post -Headers $h -ContentType "application/json" `
  -Body '{"name":"Exact Match","kind":"rule","metrics":[{"name":"accuracy","direction":"higher_is_better"}],"config":{}}' `
  "$base/v1/evaluators"

# Suite / Target
Invoke-RestMethod -Method Post -Headers $h -ContentType "application/json" `
  -Body '{"name":"Default Suite","description":"demo","config":{}}' `
  "$base/v1/suites"

Invoke-RestMethod -Method Post -Headers $h -ContentType "application/json" `
  -Body '{"name":"Demo Target","description":"http target","config":{"adapter":"http_json","url":"http://example.com"}}' `
  "$base/v1/targets"
```

> 当前 REST 的 evaluator/suite/target 端口是**内存适配器**，API 进程重启后清空；MCP 评测读取的是数据库表。需要持久化时请使用评测模块的 DB 写入路径或等待 adapter 接线。

---

## 4. Run

Web：`/runs` 列表，`/runs/:id` 查看状态、进度、成本、明细；`/runs/:id/compare` 对比基线。

API：

```powershell
Invoke-RestMethod -Method Post -Headers $h -ContentType "application/json" `
  -Body '{
    "suite_id":"<SUITE_ID>",
    "suite_version":"1",
    "dataset_id":"<DATASET_ID>",
    "dataset_version":1,
    "target_config":{"adapter":"http_json","url":"http://example.com"}
  }' `
  "$base/v1/runs"

Invoke-RestMethod -Headers $h "$base/v1/runs?limit=20"
Invoke-RestMethod -Headers $h "$base/v1/runs/<RUN_ID>"
Invoke-RestMethod -Headers $h "$base/v1/runs/<RUN_ID>/items?limit=20"
Invoke-RestMethod -Headers $h "$base/v1/runs/<RUN_ID>/cancel" -Method Post
```

> 当前 REST 的 run 端口是内存适配器；MCP 的 `get_run`/`get_run_items` 读取数据库。

---

### 4.1 真实评测（推荐）

REST `/v1/runs` 当前是内存适配器，不会执行真实 Agent。要产生可被 MCP/报告读取的数据库 Run，使用：

```powershell
cd E:\WORKSPACE\Pingce
$env:PINGCE_DATABASE_URL = "mysql+pymysql://root:change-me-root@127.0.0.1:13306/pingce?charset=utf8mb4"

python scripts\run_evaluation.py `
  --tenant-id <TENANT_ID> `
  --dataset-id <DATASET_ID> `
  --dataset-version 1 `
  --adapter echo
```

输出包含 `run_id`、状态、条数与指标。结果写入 `run` / `run_item` / `score`，随后：

```powershell
Invoke-RestMethod -Headers $h "$base/v1/reports/<RUN_ID>?format=markdown"
```

接真实 HTTP Agent：

```powershell
python scripts\run_evaluation.py `
  --tenant-id <TENANT_ID> `
  --dataset-id <DATASET_ID> `
  --dataset-version 1 `
  --adapter target `
  --target-config deploy\targets\http_json.example.json
```

接 OpenAI 兼容模型：

```powershell
$env:OPENAI_API_KEY = "..."
python scripts\run_evaluation.py `
  --tenant-id <TENANT_ID> `
  --dataset-id <DATASET_ID> `
  --dataset-version 1 `
  --adapter target `
  --target-config deploy\targets\openai_compat.example.json
```

规则评分器支持 `exact_match`、`contains`、`token_f1`、`regex`，通过 `--rule` 选择；期望值默认取样本 payload 的 `answer` 字段，可用 `--expected-field` 修改。

## 5. 门禁 Gate

Web：`/gates` 输入 Suite ID + Run ID，展示逐规则 `expected / actual / passed / evidence_ref`，失败行高亮。

API：

```powershell
Invoke-RestMethod -Headers $h "$base/v1/gates/<SUITE_ID>/<RUN_ID>"
```

MCP：`check_gate {"suite_id":"...","run_id":"..."}`

---

## 6. 报告

Web：`/reports` 输入 Run ID，可切换 JSON / Markdown / CSV / JUnit，Markdown 安全渲染，支持导出与分享链接。

API：

```powershell
# 报告
Invoke-RestMethod -Headers $h "$base/v1/reports/<RUN_ID>?format=markdown"

# 分享链接（TTL 1 小时）
Invoke-RestMethod -Method Post -Headers $h -ContentType "application/json" `
  -Body '{"ttl_seconds":3600}' `
  "$base/v1/reports/<RUN_ID>/share"

# 读取分享
Invoke-RestMethod "$base/v1/share/<TOKEN>"
```

> 报告读取数据库中的 Run；当前 REST 的 run 创建走内存适配器，所以刚通过 REST 创建的 Run 可能没有报告。MCP 读的是数据库。

---

## 7. Badcase 检索

Web：`/badcases`，支持关键字/语义检索，`degraded=true` 时显示降级提示。

API：

```powershell
Invoke-RestMethod -Method Post -Headers $h -ContentType "application/json" `
  -Body '{"query":"wrong answer","dataset_id":"<DATASET_ID>","tags":[],"limit":20}' `
  "$base/v1/badcases/search"
```

MCP：`search_badcases {"query":"...","limit":10}`

当前 SQL 后端在无 Qdrant 时使用失败样本关键字兜底，并返回 `degraded=true`。

---

## 8. 功能测试

Web：`/functional` 列表，`/functional/:id` 查看步骤、耗时、截图/console/network/video/trace 证据与视觉差异。

API：

```powershell
Invoke-RestMethod -Headers $h "$base/v1/functional/runs?limit=20"

Invoke-RestMethod -Method Post -Headers $h -ContentType "application/json" `
  -Body '{"suite_id":"<SUITE_ID>","case_ids":["<CASE_ID>"]}' `
  "$base/v1/functional/runs"

Invoke-RestMethod -Headers $h "$base/v1/functional/runs/<RUN_ID>"
```

---

## 9. 管理面

Web：`/admin`（默认 demo scope 下隐藏；需要 `admin:read`）。

API：

```powershell
Invoke-RestMethod -Headers $h "$base/v1/admin/tenants"
Invoke-RestMethod -Headers $h "$base/v1/admin/users"
Invoke-RestMethod -Headers $h "$base/v1/admin/api-keys"
Invoke-RestMethod -Headers $h "$base/v1/admin/providers"
```

> 当前 admin REST 端口是内存适配器；生产管理请以数据库/身份模块的实际写入路径为准。

---

## 10. MCP（推荐给 Agent）

MCP 是当前的**完整 SQL 只读数据面**，适合 Claude/Cursor/自定义 Agent 查询平台数据。

- 地址：`http://127.0.0.1:8765/mcp`
- 认证：`Authorization: Bearer pk_dev_...`
- 传输：Streamable HTTP

Cursor / 通用配置：

```json
{
  "mcpServers": {
    "pingce": {
      "url": "http://127.0.0.1:8765/mcp",
      "headers": {
        "Authorization": "Bearer pk_dev_..."
      }
    }
  }
}
```

工具：

| 工具 | 用途 |
|---|---|
| `list_projects` | 项目列表 |
| `search_datasets` | 数据集检索 |
| `get_dataset_schema` | 数据集 Schema |
| `preview_samples` | 样本预览（脱敏） |
| `list_evaluators` | 评分器列表 |
| `get_run` | Run 摘要 |
| `get_run_items` | Run 明细 |
| `compare_runs` | Run 对比 |
| `search_badcases` | Badcase 检索（可能 `degraded`） |
| `check_gate` | 门禁结果 |

资源：

- `pingce://datasets/{dataset_id}/versions/{version}/schema`
- `pingce://runs/{run_id}/summary.json`
- `pingce://runs/{run_id}/report.md`

示例对话：

```text
列出当前租户的所有项目
→ list_projects {}

Demo Dataset 里有哪些样本？
→ search_datasets {"query":"Demo"}
→ preview_samples {"dataset_id":"...","version":1,"limit":10}
```

---

## 11. API 约定

- Base：`/v1`
- 认证：`Authorization: Bearer <api_key>`
- 分页：`cursor` + `limit`，禁止 offset
- 幂等：创建类请求支持 `Idempotency-Key`
- 错误：

```json
{
  "code": "NOT_FOUND",
  "message": "Not found",
  "trace_id": "...",
  "details": {}
}
```

- Scope：`projects:read/write`、`datasets:read/write`、`runs:read/write`、`evaluators:read/write`、`gate:read`、`reports:read`、`badcases:read`、`functional:read/write`、`admin:read/write`、`platform:admin`

---

## 12. 当前实现边界

| 能力 | 状态 |
|---|---|
| 项目/数据集/版本/样本（REST） | SQL-backed |
| 报告（REST） | SQL-backed（需要数据库中的 Run） |
| MCP 十个工具/三个资源 | SQL-backed 只读 |
| Datasource、Run、Evaluator/Suite/Target、Gate、Badcase、Functional、Admin（REST） | 内存适配器，API 重启后重置 |
| 前端 | 覆盖全部页面；数据取决于对应 API 端口 |

这是当前版本的已知边界，后续可以继续补 REST adapter，让所有页面与 MCP 使用同一套数据库数据。

---

## 13. 常见问题

| 现象 | 处理 |
|---|---|
| `Access denied for user 'root'` | 用 13306，不要用 3306（waimai-mysql） |
| 401 | Key 前缀与 `PINGCE_ENV` 不一致；dev 用 `pk_dev_...` |
| 页面空 | 执行 `scripts/seed_demo.py` 或通过 API 创建 |
| MCP 空 | 设置 `PINGCE_MCP_SERVICES_FACTORY=app.services.readonly:build_readonly_services` 和 `PINGCE_MCP_DB_DSN` |
| 报告 404 | 数据库中没有该 Run；REST run 当前走内存 |
| 端口占用 | 修改 `deploy/.env` 的 `*_PORT` 后 `docker compose up -d` |
| 前端请求失败 | 确认 API 在 `127.0.0.1:8000`，Vite 代理 `/v1` |
