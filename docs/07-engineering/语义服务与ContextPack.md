# 语义服务与 Context Pack

P1 设计基线，按 [ADR-004](../05-adrs/ADR-004-可执行本体与联合版本.md) 与 [P1 接口契约](./P1接口契约.md) §8。Context Pack 是最小语义上下文，不是流程编排或第六个工具。

## 1. 服务分层

| 入口 | 用途 |
|---|---|
| MCP Runtime | DeepSeek Harness 经 JSON-RPC 使用五工具 |
| MCP Resources（可选） | 读取类型、联合版本元数据和场景上下文 |
| REST | 门户业务验证与内部调用同一引擎；`GET /api/v1/mcp/catalog` 只返回目录 |
| Context Pack | `POST /api/v1/context-packs` 或 `onto://context/{scenarioKey}` |

每次入口由服务端固定活动 `releaseSetId`，只读取该清单中的 `core` 与 `itsm` 确切成员；标签仅展示。一次请求内解析器、规则、证据、注册表、审计使用同一快照。新请求发现换版需刷新上下文，不携旧能力静默执行；历史查看不激活。

## 2. 五工具与平台能力

| 名称 | 允许 | 禁止 |
|---|---|---|
| `query_object` | `type + id` 精确读，或 `function + params` 具名只读调用 | 两组混用、无名全表列表、借读执行 Action |
| `traverse_graph` | 按已声明的有向路径逐跳解析，默认 2 跳、最多 3 跳 | 无白名单全图遍历、按姓名补键 |
| `semantic_search` | 检索白名单内的历史/知识摘要并核实证据 | 完整单号查向量；命中返回 `route=exact` |
| `execute_action` | 同一动作的 `preview` 与 `submit` | 绕过服务端确认 |
| `get_evidence` | 按 `evidenceId`、`ticketNo` 或 `knowledgeId` 获取许可字段 | 用证据引用绕过字段白名单 |

跨包按 `packageKey + localName`；工具用 `packageKey` 限定 `type` / `function` / `action`，短名仅唯一时兼容。示例：`itsm` 的 `Incident + GZ00000086` 映射 `get_incident`，列表必须点名 `query_incidents`。`scope` 若出现只作业务过滤，本期不按角色固定 `mine`。类型说明走 REST 或 Resource。实际 JSON-RPC 包装见 [MCP 规格](./MCP-JSON-RPC规格.md)。

## 3. execute_action 预演与提交

1. `preview` 校验参数，可只读查询业务事实，求值命名规则。`preview_ok` 返回 `impact` 和 `confirmToken`；`pending` / `rejected` 不发可执行令牌。预览不写源系统。
2. L1 也须在展示影响后由用户明确确认。`submit` 携原 `clientKey`、参数与令牌。先鉴别同主体同请求的已有结果；新执行才检查一次性令牌（默认 10 分钟），绑定本人、场景、包限定动作、目标、参数摘要、键、`releaseSetId` 与指针代次，重验实时事实及规则。
3. `executed` 仅表示收到确定生效回执。`rejected/release_changed` 必须重新预览确认；`pending` 不表示写成；`unknown` 只核对，禁止自动重试或换键重发。详见[运行时 §4](./运行时引擎与适配器框架.md)。

## 4. Context Pack 最小版

### 4.1 裁剪顺序

- 核验可信身份与 `scenarioKey` 可用范围。Scenario 是引用声明，显式选择对象、字段、可走关系路径、Function、Action、规则和证据范围。场景不是独立在线版本成员，也不复制类型。
- `有效范围 = 当前集合已登记 ∩ Scenario 显式最小集`。依赖可用于内部解析，不因 imports 或 1-hop 自动公开。路径必须逐跳包含端点和关系；不满足时不暴露。规则所需证据不可满足时不得宣称动作可执行。本期不按角色裁剪。
- `taskHint` / `objectFocus` 仅在有效范围内进一步缩小；只给允许的键和必要字段（默认每类最多 8 个），不返回实例明细、身份令牌或不可见动作。缺场景或名称歧义不得默认全域。

P1 场景声明见 [Core 空间治理 §7](./Core最小本体与空间治理.md)：`itsm-self-service` 用于本人报障，`itsm-ops-inquire` 用于读，`itsm-follow-up` 用于催办。三个声明随 `itsm` 成员发布，不对应新菜单或新工具。

### 4.2 请求

```json
{
  "scenarioKey": "itsm-self-service",
  "taskHint": "帮我给自己报障",
  "objectFocus": {"packageKey": "itsm", "type": "Incident"}
}
```

`objectFocus.id` 可选。集合由服务端确定，不接受客户端单包 `releaseId` 覆盖。

### 4.3 响应示例（本人报障场景）

```json
{
  "releaseSetId": "bf09e762-7c9c-48ad-a747-8158bdf15369",
  "releaseTag": "0.3.2",
  "ontologyVersion": "0.3.2",
  "scenarioKey": "itsm-self-service",
  "types": [{
    "packageKey": "itsm", "localName": "Incident",
    "iri": "https://omp.local/ontology/itsm#Incident",
    "label": "故障单", "primaryKey": "ticketNo", "properties": ["ticketNo"],
    "links": [], "synonyms": ["报障单"]
  }],
  "functions": [],
  "actions": [{"packageKey": "itsm", "localName": "create_incident", "name": "create_incident", "risk": "L1"}],
  "constraintsNote": "仅本人建单，需标题、描述、联系方式及明确确认",
  "evidenceRequirements": ["创建成功须有源系统返回的 ticketNo"],
  "traceId": "sample-01"
}
```

类型描述不等于可读实例。有 `employeeCode` 的登录账号可在本人建单场景创建自己的故障单；`operatorId` 由服务端注入。场景明确允许时，才可列出 `core:Employee`（键 `employeeCode`）、`core:Organization`（键 `orgCode`）及 `worksIn`。缓存必须按集合、场景及裁剪条件隔离。

## 5. 统一结果信封

业务验证、REST 运行时和 MCP 工具共享 `data` 与 `meta`，下例为**样例事实，非真实查单**。目录及 Pack 保持 §4 和主契约的顶层字段；接口错误另见 [API 错误码](./API错误码与补充端点.md)。

```json
{
  "data": {"found": true, "ticketNo": "GZ00000086", "rawStatus": "处理中", "status": "open"},
  "meta": {
    "releaseSetId": "bf09e762-7c9c-48ad-a747-8158bdf15369",
    "ontologyVersion": "0.3.2", "scenarioKey": "itsm-ops-inquire",
    "traceId": "sample-02", "environment": "sample",
    "source": [{"system": "itsm", "ref": "GZ00000086", "observedAt": "2026-12-19T09:12:00+08:00"}],
    "quality": {"statusMapped": true}, "rules": []
  }
}
```

执行依据按调用补充限定能力、来源与取数时间、证据引用、`rules[]`（规则及修订、事实摘要、判定、`reason`）。关系逐跳给出方向、绑定、目标与未解析原因。Action 以 `data.outcome` 和回执说明是否写入。幂等重取标明原执行集合，不把旧回执说成本轮新写。

## 6. 隔离与验收

- PQ-3/4：同场景下目录、Pack 与工具实际能力一致；未登记调用无源请求。
- PQ-7：受控样例逐跳有证据；`live` 缺处理人编码时止步并解释，`sample` 的 `verified` 不覆盖现场缺口。
- PQ-9：切换集合后刷新 Pack，旧确认不能提交；无证据不编造结论，`traceId` 可追溯脱敏审计。
