# API 错误码与补充端点

P1 设计，补充 [P1 接口契约](./P1接口契约.md)。未写前缀的 REST 路径均相对 `/api/v1`。本页不表示 S0 已提供这些接口。

## 1. 错误与业务结果

请求未能进入业务处理或读接口失败，使用 HTTP 状态与统一错误体：

```json
{
  "code": "draft_conflict",
  "message": "草稿已被他人更新",
  "details": { "etag": 3 }
}
```

| HTTP | code | 含义 |
|---|---|---|
| 400 | `validation_error` | 字段、类型、限定名歧义、混传查询分支、仅凭标签或 `releaseId` 请求切换 |
| 401 | `unauthenticated` | 缺少有效认证 |
| 403 | `not_authorized` | 场景不允许或能力未登记 |
| 404 | `not_found` | 资源不存在；已完成精确查单但查无数据用 `found:false` |
| 409 | `draft_conflict` | `If-Match` 失效、候选批次的草稿或 imports 快照已变化，或无法安全撤销 |
| 409 | `package_conflict` | 包键已占用；不能覆盖既有包 |
| 409 | `publish_blocked` | 报告不匹配、必检未过、旧单包发布入口 |
| 409 | `impact_blocked` | 删除仍被引用的模型元素，或恢复/撤销导致依赖悬空 |
| 409 | `catalog_stale` | P1 差量：候选引用的目录快照已过期、采集失败，或已上线 SQL 映射与当前目录不兼容。不换渠。 |
| 409 | `release_changed` | `expectedReleaseSetId` 切换冲突，或新版查询浏览仍携带旧集合。没有可用活动集合时使用 `dependency_unavailable`。 |
| 422 | `precondition_failed` | 非 Action 请求不满足业务前置 |
| 502 | `adapter_error` | 读取源系统失败或响应不符合契约 |
| 503 | `adapter_not_ready` | 所需真实适配器能力未验证或未启用 |
| 503 | `dependency_unavailable` | 无完整可用活动集合或依赖不可用 |
| 504 | `timeout` | 只读请求超时 |

已进入 Action 管线的业务判定使用 HTTP 200 的 `data.outcome`，并按[统一信封](./语义服务与ContextPack.md)附 `meta.releaseSetId`、`traceId` 和执行依据。错误体的 `details` 若已有定位信息也应给出受限追踪引用；不暴露令牌、联系方式、其它主体结果或源堆栈。

| outcome | 含义及 `data.reason` 示例 |
|---|---|
| `preview_ok` | 预览完成，未业务写；返回 `impact` 和一次性 `confirmToken` |
| `pending` | 缺业务字段（`missing`）、待确认事实/审批，或同请求 `in_flight`；不发起第二次写 |
| `rejected` | `not_authorized`、`validation_error`、`precondition_failed`、`not_found`、`not_open`、`urge_throttled` 等确定拒绝；样例催办预览关闭或未知状态分别返回 `incident_closed`、`incident_status_unknown`，无确认凭据 |
| `rejected` | `token_invalid`、`token_reused`、`stale_precondition`、`release_changed`、`idempotency_conflict`；无新写 |
| `executed` | 源系统确定生效，附允许的回执；重取原结果不代表再次执行 |
| `unknown` | 写超时、断连、结果不明的 5xx 或崩溃后无法判断，禁止自动重试或换键，按原记录核对 |

`rejected/release_changed` 表示实际切换后旧预览失效，即使切回也须重新预览并确认；区别于治理接口的 HTTP 409。缺 `contact` 可追问；缺可信身份不能用业务字段补齐。`route=exact` 是读取路由提示，不是错误。MCP 映射见 [JSON-RPC 规格](./MCP-JSON-RPC规格.md)。

## 2. 认证

`POST /api/v1/auth/login` 为 P1 门户本地登录：

```json
{ "username": "engineer", "password": "..." }
```

返回 `token`、`userId`、`employeeCode`、`expiresIn`。`GET /api/v1/auth/me` 返回当前主体。本期不返回角色。Harness 鉴权系统就绪后再对接，见[身份细设](./身份与请求上下文-可演进.md)。

## 3. 草稿乐观锁

模型增改、结构文件导入与 AI 选择均返回同构变更预览，不直接改草稿。确认及撤销等实际写入带 `If-Match: <etag>`，成功返回 `ETag: <new>`，更新修订并使旧报告失效。冲突不部分写入。详见主契约 §3.1。

## 4. 约束、Scenario 与影响

| 路径 | 约定 |
|---|---|
| `POST /object-types/{id}/constraints` | 拟改形状约束，不作为业务求值器 |
| `GET/POST /packages/{packageKey}/scenarios` | 读取或拟改场景，显式引用限定对象、字段、关系路径、能力、规则与证据要求；不编排 |
| `GET /object-types/{id}/impact` | 按稳定 `elementId` 返回引用与影响，未解除的引用阻止删除 |

```json
{ "links": [], "functions": [], "actions": [], "importers": [], "resolvers": [], "bindings": [], "rules": [], "scenarios": [] }
```

## 5. 同步与管理

`POST /api/v1/admin/sync/{specKey}` 由登录用户触发投影；`GET /api/v1/admin/sync/{specKey}/status` 查询。记录 `releaseSetId`、规格修订、批次与时间；调用失败不伪造成功或清空上一兼容批次。

## 6. 工作台

`GET /api/v1/workbench/summary` 示例（计数仅示意）：

```json
{
  "releaseSetId": "bf09e762-7c9c-48ad-a747-8158bdf15369",
  "releaseTag": "0.3.2",
  "objectTypeCount": 12,
  "linkTypeCount": 15,
  "functionCount": 4,
  "actionCount": 2,
  "failedCheckCount": 0,
  "pendingCandidates": 0
}
```

草稿、失败项和候选另按草稿定位。待处理项提供包、可用的元素或候选标识、能力与阻断原因，指向已有页面；样例与现场分别标 `sample` / `live`，不以映射比例代替可用性。

## 7. 分页约定

平台列表：`?page=1&pageSize=20` → `{ items, total, page, pageSize }`。业务列表经具名 Function 的已登记参数调用，不把平台分页字段假定为 ITSM 源参数。

## 8. Idempotency

Action 请求顶层 `clientKey`，可选 HTTP `Idempotency-Key` 须同值。主体、包、动作和键联合去重，版本不参与唯一键。先验证主体，同请求优先返回已有记录；同键异参拒绝。新执行才校验令牌、集合及实时前置并原子占位。`unknown` 不可重发。见[运行时 §4.1](./运行时引擎与适配器框架.md)。
