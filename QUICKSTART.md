# Pingce Quickstart

5 分钟从登录到调用 API / MCP。

## 0. 前置检查

```powershell
docker compose -f deploy/compose.yaml ps
curl http://127.0.0.1:8000/healthz
curl http://127.0.0.1:8765/healthz
```

预期：MySQL/Redis/API/MCP 为 `Up (healthy)`，两个 health 返回 `{"status":"ok"}`。

## 1. 登录 Web

1. 启动前端：
   ```powershell
   cd frontend
   npm install
   npm run gen:api
   npm run dev
   ```
2. 打开 http://localhost:5173
3. API Key 填 bootstrap 输出的 `pk_dev_...`
4. 租户可留空（由 Key 解析）

## 2. 写入演示数据

如果项目/数据集为空，用 seed 脚本写入：

```powershell
cd backend
$env:PINGCE_DATABASE_URL = "mysql+pymysql://root:change-me-root@127.0.0.1:13306/pingce?charset=utf8mb4"
python ..\scripts\seed_demo.py --tenant-id <TENANT_ID>
```

`TENANT_ID` 是 bootstrap 输出的 `tenant_id=...`。

seed 会创建：

- `Demo Project`
- `Demo Dataset`
- 版本 1，3 条样本（question / answer）

## 2.1 运行一次真实评测

REST `/v1/runs` 当前是内存适配器；真实评测用脚本写入数据库，MCP/报告可直接读取：

```powershell
cd E:\WORKSPACE\Pingce
$env:PINGCE_DATABASE_URL = "mysql+pymysql://root:change-me-root@127.0.0.1:13306/pingce?charset=utf8mb4"

python scripts\run_evaluation.py `
  --tenant-id <TENANT_ID> `
  --dataset-id <DATASET_ID> `
  --dataset-version 1 `
  --adapter echo
```

会输出：

```text
run_id=...
status=succeeded
items total=3 succeeded=3 failed=0
metrics=accuracy=1.0000
report=http://127.0.0.1:8000/v1/reports/<RUN_ID>?format=markdown
```

- 在 Web `/reports` 输入 `run_id` 查看报告/导出/分享
- MCP 用 `get_run {"run_id":"..."}` 读取同一份结果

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

## 3. Web 页面

| 页面 | 用途 |
|---|---|
| `/` | 工作台计数 |
| `/projects` | 项目列表（SQL） |
| `/datasets` | 数据集列表（SQL）；详情页可看 Schema/样本 |
| `/runs` | Run 列表（当前 REST 端口为内存适配器） |
| `/evaluators` | 评分器 / Suite / Target 创建编辑（内存） |
| `/gates` | 输入 Suite ID + Run ID 查询门禁结果 |
| `/reports` | 输入 Run ID 查看 Markdown/JSON/CSV/JUnit，导出/分享 |
| `/badcases` | 语义/关键字 Badcase 检索 |
| `/functional` | 功能测试 Run 列表与详情 |
| `/admin` | 管理入口（默认 demo scope 下隐藏） |

## 4. API 快速调用

```powershell
$base = "http://127.0.0.1:8000"
$key  = "pk_dev_..."
$h    = @{ Authorization = "Bearer $key" }

# 项目
Invoke-RestMethod -Headers $h "$base/v1/projects"

# 数据集
$projects = Invoke-RestMethod -Headers $h "$base/v1/projects"
$projectId = $projects.items[0].id
Invoke-RestMethod -Headers $h "$base/v1/datasets?project_id=$projectId"

# 样本
$datasets = Invoke-RestMethod -Headers $h "$base/v1/datasets?project_id=$projectId"
$datasetId = $datasets.items[0].id
Invoke-RestMethod -Headers $h "$base/v1/datasets/$datasetId/versions/1/samples?limit=10"
```

新建项目：

```powershell
Invoke-RestMethod -Method Post -Headers $h -ContentType "application/json" `
  -Body '{"name":"My Project","description":"hello"}' `
  "$base/v1/projects"
```

新建数据集：

```powershell
Invoke-RestMethod -Method Post -Headers $h -ContentType "application/json" `
  -Body "{`"project_id`":`"$projectId`",`"name`":`"My Dataset`",`"tags`":[`"demo`"]}" `
  "$base/v1/datasets"
```

完整 API：http://127.0.0.1:8000/docs

## 5. MCP 接入 Agent

MCP 地址：`http://127.0.0.1:8765/mcp`  
认证头：`Authorization: Bearer pk_dev_...`

### Cursor / 通用 HTTP MCP 配置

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

### MCP Inspector

```powershell
npx @modelcontextprotocol/inspector
```

填写 URL 和 Authorization header。

可用工具：

`list_projects`、`search_datasets`、`get_dataset_schema`、`preview_samples`、
`list_evaluators`、`get_run`、`get_run_items`、`compare_runs`、
`search_badcases`、`check_gate`

例：

```text
列出当前租户的项目
→ list_projects {}

查看 Demo Dataset 的样本
→ search_datasets {"query":"Demo"}
→ preview_samples {"dataset_id":"...","version":1,"limit":10}
```

## 6. 常见问题

| 现象 | 处理 |
|---|---|
| `Access denied for user 'root'` | 你连到了 3306（waimai-mysql）；Pingce 用 **13306** |
| 页面没有项目/数据集 | 执行 `scripts/seed_demo.py` |
| 页面有项目但 MCP 没有 | MCP 读 SQL；确认 `PINGCE_MCP_SERVICES_FACTORY` 与 `PINGCE_MCP_DB_DSN` 已配置 |
| 401 | Key 前缀必须是 `pk_dev_`，与 `PINGCE_ENV=dev` 匹配 |
| 端口占用 | 复制 `deploy/.env.example` 到 `deploy/.env`，修改端口后重新 `up -d` |
| 前端请求失败 | Vite 把 `/v1` 代理到 `127.0.0.1:8000`，确认 API 在 8000 |

## 下一步

- 完整说明：[`docs/user-guide.md`](./docs/user-guide.md)
- 启动/端口/完全本地模式：[`docs/runbooks/local-startup.md`](./docs/runbooks/local-startup.md)
- 可观测性：[`docs/runbooks/observability.md`](./docs/runbooks/observability.md)
