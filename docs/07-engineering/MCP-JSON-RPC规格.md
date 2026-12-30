# MCP JSON-RPC 规格（五工具）

P1 设计，按 [ADR-004](../05-adrs/ADR-004-可执行本体与联合版本.md) 和 [P1 接口契约](./P1接口契约.md) §5、§8。S0 的 REST 目录不是 MCP 传输联调证据。

## 1. 传输与身份

生产目标 Streamable HTTP `POST {KERNEL}/mcp`，可独立部署同引擎 MCP Server；开发可用 stdio，语义不变。按客户端与服务端协商的协议版本完成 `initialize`、`notifications/initialized` 后调用 `tools/list`、`tools/call`；JSON-RPC `id` 只关联响应，不等于 `clientKey`。

```http
Authorization: Bearer <token>
X-Trace-Id: <dsh-session-id>
```

若采用可信网关，`X-User-Id`、`X-Operator-Id` 只由受信边界清洗后注入，不能信任调用方自报。Harness 鉴权系统就绪后再对接传输，见 [身份细设](./身份与请求上下文-可演进.md)。P1 受保护读取与写操作都要求有效主体；stdio 不豁免。本期不传输角色。

`tools/list` 固定五个名字，描述中的可见能力按 [Context Pack](./语义服务与ContextPack.md) 同口径裁剪。每次调用独立认证，固定活动 `releaseSetId`，核验 `scenarioKey`。`packageKey` 限定类型、函数或动作的本地名；短名仅在可见范围唯一时兼容。禁止由参数指定旧版本执行或代填报告人。

## 2. tools/call

首例为完整 JSON-RPC 请求，其余为 `params`。所有示例均为设计样例 `sample`，不宣称 `live`。

### 2.1 query_object

```json
{
  "jsonrpc": "2.0", "id": 1, "method": "tools/call",
  "params": {
    "name": "query_object",
    "arguments": {"scenarioKey": "itsm-ops-inquire", "packageKey": "itsm", "type": "Incident", "id": "GZ00000086"}
  }
}
```

```json
{
  "name": "query_object",
  "arguments": {
    "scenarioKey": "itsm-ops-inquire", "packageKey": "itsm",
    "function": "query_incidents", "params": {"scope": "mine"}
  }
}
```

`inputSchema` 用 `oneOf`，除共同范围字段外恰选一组，拒绝混传、缺项及未声明字段：

- `type + id`：按 Object Resolver 的 `exactFunctionId` 读一个业务键。故障单原样传给 `get_incident(ticketNo)`，未找到返回 `found:false`，绝不附相似结果。
- `function + params`：只能调用已登记的具名只读 Function，参数按其 Schema 校验；条件列表走 `listFunctionId` 对应的 `query_incidents`，不是传空 `id` 扫表。未证明 `selfList` 接通不可返回假空列表。本期不按角色固定 `mine`。

### 2.2 traverse_graph

```json
{
  "name": "traverse_graph",
  "arguments": {
    "scenarioKey": "itsm-ops-inquire", "packageKey": "itsm",
    "startType": "Incident", "startId": "GZ00000086",
    "relations": ["assignedTo", "worksIn"], "maxHops": 2
  }
}
```

示例要求场景允许两跳，`assignedTo` 属于 `itsm`，`worksIn` 属于 `core`。`relations` 非空，按顺序解析；短名不唯一时用 `{ "packageKey": "core", "localName": "worksIn" }` 限定。`maxHops` 默认 2、上限 3，不接受超界路径。按每跳 RelationBinding 执行，返回路径、来源、时间、证据和停止原因。只有 `assignmentTo` 姓名时处理人未解析，不猜员工或继续查组织。

### 2.3 semantic_search

```json
{
  "name": "semantic_search",
  "arguments": {"scenarioKey": "itsm-ops-inquire", "packageKey": "itsm", "text": "邮箱登不上", "topK": 5, "scope": "itsm_resolution"}
}
```

`scope` 只能缩小可见检索范围。按登记策略识别完整单号（如 `^(GZ|FW|GY|BG)\d{8}$`），返回 `{ "route":"exact", "candidates":[], "hint":"use query_object" }`，不查向量。开放描述只给有权、回读可核实的候选，附单号或知识 ID，不推定同一事件。

### 2.4 execute_action

```json
{
  "name": "execute_action",
  "arguments": {
    "scenarioKey": "itsm-follow-up", "packageKey": "itsm", "action": "urge_incident",
    "mode": "preview", "params": {"ticketNo": "GZ00000086"},
    "clientKey": "8f1c0b2e-3d4a-4c5b-9e6f-001122334455"
  }
}
```

- `mode` 缺省为 `preview`。先校验参数与规则；可只读回源，禁止业务写。只有 `preview_ok` 签发 `confirmToken`，L1 也必须展示影响并由用户明确确认。催办示例仅表示平台调用格式，源薄 API 待联调。
- `submit` 保留同一组字段和值，改 `mode` 并增加 `confirmToken`。先按可信主体识别同键同请求；新执行才校验一次性令牌（默认 10 分钟）、包限定动作、本人、场景、目标、参数摘要、`clientKey`、`releaseSetId` 和代次，并重验实时前置。`release_changed` 要重新预览确认；`unknown` 禁止重试或换键重发。详见[运行时 §4](./运行时引擎与适配器框架.md)。
- 本人报障使用 `itsm-self-service`；有人员编码的登录账号都可为自己建单；`operatorId` 由服务端取 `employeeCode`。本期不按角色裁剪查单或催办。

### 2.5 get_evidence

```json
{
  "name": "get_evidence",
  "arguments": {"scenarioKey": "itsm-ops-inquire", "packageKey": "itsm", "ticketNo": "GZ00000021", "knowledgeId": null}
}
```

`evidenceId`、`ticketNo`、`knowledgeId` 恰有一个非空。重新核验场景、来源和版本适用性；只返回允许的证据字段及来源、时间，不能借引用读取原始请求。

## 3. 结果与错误

`tools/call` 的 JSON-RPC `result.content` 以 `text` 承载序列化的统一业务信封；若协议支持 `structuredContent`，其内容须与文本一致。协议层解析错误、未知方法、无效工具参数按 JSON-RPC `error` 处理，不把 `outcome` 冒充 RPC 错误码。

| 层 | 示例 | 处理 |
|---|---|---|
| 传输认证 | 401 | 不进入工具执行 |
| 工具调用失败 | `not_authorized`、`validation_error`、`adapter_not_ready`、`timeout` | `result.isError=true`，内容为 `code/message/details` |
| 业务结果 | `pending`、`rejected`、`unknown`、`executed`、`preview_ok` | 按 `data.outcome` 与 `reason` 解释，不能以 HTTP 200 或 RPC 成功判定已写 |
| 精确旁路 | `route=exact` | 路由提示，不是失败或第六个工具 |

## 4. Resources（可选）

`onto://release/current` 提供集合元数据；`onto://types/{packageKey}/{localName}` 提供受限类型描述（旧 `onto://types/{localName}` 仅唯一时）；`onto://context/{scenarioKey}` 对应 `POST /api/v1/context-packs`。资源与业务调用执行相同裁剪，不另增工具。

## 5. 与 REST 对等

MCP 与 `/api/v1/runtime/**` 共享引擎、幂等记录、执行依据与审计。交叉验证 REST 预览、MCP 同主体提交及反向重取：同键只有一次写；切版后的未用令牌拒绝。`GET /api/v1/mcp/catalog` 只用于发现，不能替代 `tools/list` / `tools/call` 实测。
