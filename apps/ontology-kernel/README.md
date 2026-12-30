# ontology-kernel

OntoCore 后端主仓。设计依据：`docs/`（D1–D9 已冻结）。

## 启动

```powershell
cd apps/ontology-kernel
py -3.12 -m pip install -e ".[dev]"
py -3.12 -m uvicorn app.main:app --host 127.0.0.1 --port 8787 --reload
```

- Health: http://127.0.0.1:8787/health  
- OpenAPI: http://127.0.0.1:8787/docs  
- Spaces: http://127.0.0.1:8787/api/v1/spaces  
- MCP catalog: http://127.0.0.1:8787/api/v1/mcp/catalog  

## PostgreSQL 独立测试（P1-02 / P1-03）

[首版迁移](migrations/001_draft_model.sql)落地包、草稿、imports、稳定元素、不可变修订、草稿头及对象/属性/关系定义。用 **PostgreSQL 16 / psql SQL 迁移**；应用读取使用 **Psycopg 3**。迁移按版本记账、事务化，已应用的 `001` 不再改写；后续追加新版本。执行目标必须是明确选定的空开发库或隔离测试库，不对现有业务库直接执行。

在 Docker Desktop 已启动、Docker Engine 版本为 28 或以上时，进入 `apps/ontology-kernel` 后运行（Git Bash）：

```bash
py -3.12 -m pip install -e '.[dev]'
docker --context desktop-linux pull docker.io/library/postgres:16
ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider
```

测试会生成独立 Compose 项目名和临时数据库口令，自动选择 `127.0.0.1` 的空闲端口，每个测试创建独立库，结束时只拆除本次容器及卷。只接受本机 Docker context；不读取项目 `.env`、不采用 `DATABASE_URL` 或外部数据库地址，未显式启用时会跳过数据库集成测试。测试必须使用空库验证迁移重跑、约束失败回滚和服务器重启；若 Docker 已启动但没有本地镜像，请先显式执行上面的 `pull`。

## 关系基数变更（P1-03 首切片）

[迁移 002](migrations/002_draft_changes.sql) 在 `001` 之后增加变更集、前后像和治理审计。已注册三条 [P1 治理路由](../../docs/07-engineering/P1接口契约.md)，只支持草稿中一条既有关系的手工基数修改：

- `POST /api/v1/packages/{packageKey}/drafts/{draftId}/changes/preview`：只保存待确认记录；无差异不落库。
- `POST /api/v1/changes/{changeSetId}/confirm`：提交预览的 `If-Match`，只允许原预览者确认。
- `POST /api/v1/changes/{changeSetId}/undo`：提交当前 `If-Match`，原变更还未被覆盖时追加恢复修订；不回拨历史指针。

服务默认不连接数据库、不运行迁移、不信任客户端自报身份。未配置身份库时，无登录凭据的治理调用返回 `401`，带令牌但无法核验的调用返回 `503`。现有 S0 种子端点不变。集成测试从应用依赖注入可信测试主体或临时库连接工厂，验证 HTTP 和实际事务；没有调试身份开关。启动现场服务、发布、业务数据写入均不在本切片。`P1-07` 接入联合验证表时，必须在同一写事务内按精确报告成员失效，不能用 imports 猜测哪些草稿参与了联合验证。

## 本地登录（P1-16）

[迁移 003](migrations/003_local_identity.sql) 增加本地账号、包写授权和会话摘要。口令用 PBKDF2 保存，会话只存令牌哈希，默认 8 小时。

## 建模草稿投影（P1-03.c）

[迁移 004](migrations/004_interfaces_constraints.sql) 增加接口/约束载荷表，并在 Core 工作草稿存在时写入内置接口 `Identifiable`、`HasLifecycle`、`HasOwner`。

建模读口要求可信登录，返回真实草稿而不是 S0 种子：

- `GET /api/v1/spaces`
- `GET /api/v1/packages/{packageKey}/working-copy`
- `GET /api/v1/packages/{packageKey}/canvas`
- `PATCH /api/v1/packages/{packageKey}/canvas/layout`（只改位置/视口，不改 etag）
- `GET /api/v1/packages/{packageKey}/interfaces`
- `GET /api/v1/object-types/{id}/neighborhood?hops=1`

对象、属性、关系、接口、约束的增改走同一套 preview/confirm/undo。便捷 `POST/PATCH` 只生成预览。`mode=release` 在发布快照落地前返回 404。生产进程仍不自动连接数据库。

## 字段绑定与场景契约（P1-05）

`app/model/binding_contracts.py` 锁定 DataBinding、ObjectResolver、RelationBinding 和 Scenario 的 DTO 与正反例。回归：

```powershell
py -3.12 -m pytest -q tests/test_binding_and_scenario.py
```

本切片不注册绑定/场景写口，不改写迁移 `001`–`004`。

## 解析、绑定与场景（P1-06）

[迁移 005](migrations/005_bindings_capabilities.sql) 增加解析器、关系/字段绑定、Function/Action/规则、场景和投影规格表。不改写 `001`–`004`。

绑定与场景写口仍走 preview/confirm/undo：

- `GET/PUT /api/v1/object-types/{id}/resolver`
- `GET/PUT /api/v1/link-types/{id}/binding`
- `GET/POST /api/v1/packages/{packageKey}/functions|actions|business-rules|scenarios`
- `GET /api/v1/object-types/{id}/samples?draftId=…` 只返回隔离样例，标 `sample`

隔离样例两跳、缺码停跳、本人建单 L1 替身只在演练模块 `app/adapters/sample/`，不计 `live`。回归：

```powershell
py -3.12 -m pytest -q tests/test_p106_sample.py
ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q tests/integration/test_bindings.py
```

- `POST /api/v1/auth/login`：校验用户名和口令，返回 `token`、`userId`、`roles`、`employeeCode`、`expiresIn`
- `GET /api/v1/auth/me`：按 Bearer 令牌返回当前主体；有人员编码时由服务端注入 `authenticated_employee`
- `POST /api/v1/auth/logout`：作废当前会话
- `POST /api/v1/admin/users`、`PATCH /api/v1/admin/users/{userId}`：仅 `ont_engineer` 可维护角色、人员编码和包授权；不能手工赋予 `authenticated_employee`

## 联合校验、发布与激活（P1-07）

[迁移 006](migrations/006_release_sets.sql) 增加联合校验、不可变 Release/ReleaseSet 和 `runtime_pointer.current`。不改写 `001`–`005`。发布不等于激活；首次激活必须显式提交 `expectedReleaseSetId=null`。制品写入需要显式 `ONTOCORE_MINIO_ENDPOINT` / `ONTOCORE_MINIO_ACCESS_KEY` / `ONTOCORE_MINIO_SECRET_KEY`，不读取项目 `.env`，也不连接共享远程库。

- `POST /api/v1/release-sets/validate`
- `POST /api/v1/release-sets/publish`
- `GET /api/v1/release-sets` · `GET /api/v1/releases`
- `PUT /api/v1/runtime/current-release`

隔离回归使用本机 Docker PostgreSQL 与 Chainguard MinIO，镜像需已在本地：

```powershell
docker --context desktop-linux pull cgr.dev/chainguard/minio:latest
ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q tests/integration/test_release_sets.py
```

## 授权只读（P1-08）

运行时读取走可信 Bearer 主体，按活动 ReleaseSet 登记、场景显式范围和主体权限的交集执行。完整单号精确查未命中不降级为相似结果。样例读取标 `sample`，不接 live ITSM。E2 动作入口禁止业务写。

- `POST /api/v1/runtime/functions/{name}/invoke`
- `POST /api/v1/runtime/query-object`
- `POST /api/v1/runtime/traverse`
- `POST /api/v1/runtime/evidence`

```powershell
ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q tests/integration/test_authorized_reads.py
```

## MCP、目录与 Context Pack（P1-10）

`POST /mcp` 提供 Streamable HTTP JSON-RPC：`initialize`、`tools/list`、`tools/call`。固定五工具，与 REST 共用授权运行时。目录和 Pack 按活动集合、场景与主体权限裁剪，不接受客户端自报角色。E2 的 `execute_action` 与 REST 动作入口禁止业务写。完整单号仍走精确读，不降级为相似结果。

- `GET /api/v1/mcp/catalog`
- `POST /api/v1/context-packs`
- `POST /mcp`
- `GET /api/v1/runtime/evidence/{traceId}`

```powershell
ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q tests/integration/test_mcp_transport.py
```

## 隔离确认写（P1-11）

[迁移 007](migrations/007_confirmed_actions.sql) 增加确认令牌、幂等、催办租约和只追加审计。不改写 `001`–`006`。本人建单与原单催办只写隔离样例，预览零写，提交须服务端令牌。超时记 `unknown` 且不重发。不接 live ITSM。

- `POST /api/v1/runtime/actions/{name}/preview`
- `POST /api/v1/runtime/actions/{name}/submit`

```powershell
ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q tests/integration/test_confirmed_actions.py
```

## 投影 Worker 与相似检索（P1-09）

[迁移 009](migrations/009_projections.sql) 增加投影批次、向量文档和同步任务表。不改写 `001`–`008`。样例 Worker 只索引已关闭且有方案的故障摘要和未撤回知识；进行中状态只实时读。完整单号走精确读。回读 `closeNotes` 失败会丢弃候选，不补造方案。未显式配置 `ONTOCORE_EMBEDDING_BASE_URL`、`ONTOCORE_EMBEDDING_API_KEY`、`ONTOCORE_EMBEDDING_MODEL` 时失败关闭。隔离测试使用夹具向量，不读项目 `.env`，不接共享远程 Embedding。

- `POST /api/v1/admin/sync/{specKey}`
- `GET /api/v1/admin/sync/{specKey}/status`

```powershell
ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q tests/integration/test_projections.py
```

## 工程门禁与审计查询（P1-13）

[迁移 010](migrations/010_verification_audit.sql) 增加只追加的 `verification_run`。不改写 `001`–`009`。概览读取 `/workbench/summary` 待办；操作审计按追踪号查询业务动作、治理操作和读证据。列表不含确认令牌、口令或完整源数据。审计表缺失时查询失败关闭，独立精确读仍可用。隔离库可用 `pg_dump` / 恢复核对审计行。

- `GET /api/v1/workbench/summary`
- `GET /api/v1/audit/actions`
- `GET /api/v1/audit/governance`
- `GET /api/v1/audit/evidence`

```powershell
ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q tests/integration/test_engineering.py
```

## 包登记、导入导出与 AI 候选（P1-12）

[迁移 008](migrations/008_ai_candidates.sql) 增加候选批次表。不改写 `001`–`007`。`POST /packages` 创建隔离 Domain 草稿并引用 Core，不进入运行集合。结构 JSON 可导出再导入，导入只生成预览。OWL/SHACL 只读导出。未配置建模网关时 AI 生成失败关闭；候选入稿仍走统一预览确认，不发布。

```powershell
ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q tests/integration/test_exchange.py
```

## OA 离线复用（P1-15）

隔离样例 `OA-001` 经 `query_object`、`traverse_graph`、`get_evidence` 复用 Core 员工和组织。缺申请人编码即停止，不按姓名猜人。OA 不进入 `core` + `itsm` 运行集合，不新增 MCP 工具，不访问真实 OA。

- `POST /api/v1/offline/oa/functions/{name}/invoke`

```powershell
py -3.12 -m pytest -q tests/test_oa_reuse.py
ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q tests/integration/test_oa_reuse.py
```

生产进程默认仍不自动连接数据库。仅当显式设置 `ONTOCORE_DATABASE_URL` 时，身份与建模接口才连接该库；未设置时保持失败关闭。首个管理员需在隔离库中写入；Harness 鉴权本阶段不接。不要把项目 `.env` 当作测试输入。

## 模块

```text
app/
  api/           REST（门户 / 试跑 / 草稿治理）
  governance.py  草稿预览、确认、撤销事务
  model/         元模型与纯变更规则
  persistence/   PostgreSQL 草稿头、依赖、变更历史与审计
  runtime/       Function/Action 引擎
  adapters/itsm/ 域适配器
  release/       联合校验、编译、制品与运行指针
```

旧 `platform/backend` 仅对照，不在此目录改产品 IA。
