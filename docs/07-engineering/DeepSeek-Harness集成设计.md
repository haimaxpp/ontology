# DeepSeek Harness 集成设计

P1 设计。门户先用本地账号登录。Harness 鉴权系统就绪后再对接逐用户透传。门户业务验证、stub 或 REST 目录演示均不替代真实 MCP 联调。

## 1. 位置与职责

用户经 DSH Web UI、Agent Loop、`dsh-mcp-client` 调用 OntoCore MCP Server，再由统一 RuntimeEngine 访问业务适配器。DSH 负责对话、展示证据、采集明确确认；服务端负责身份、规则、版本、幂等和审计。Agent 不直接发 ITSM 写请求。本期不按角色授权。

## 2. 传输与身份

- 目标为 Streamable HTTP，`serverName` 示例 `onto`，URL `{KERNEL}/mcp`；开发可选 stdio。协商与消息见 [MCP 规格](./MCP-JSON-RPC规格.md)。
- Harness 鉴权系统就绪前，MCP 联调使用受控本地账号令牌，不接钢研 IAM。就绪后改为 `Authorization: Bearer <用户令牌>`、`X-Trace-Id: <DSH session id>`；方案见[身份细设](./身份与请求上下文-可演进.md)。逐会话核验主体，不共享超级账号，不允许模型传 `operatorId` 或报告人。
- 有人员编码的登录账号可为自己建单。缺编码不能提交。本期不按角色裁剪查询、检索或催办。

## 3. 工具选择与用户确认

先按场景取 [Context Pack](./语义服务与ContextPack.md)，按 `releaseSetId`、场景和主体隔离缓存。目录描述、Pack 和真实调用均取已登记 ∩ 场景。每次入口固定活动集合；换版、换人或切换场景刷新上下文，不能拿旧证据当新事实。

新域从[本体模型或 AI 建模登记隔离草稿](./门户逐页详细设计.md#11-业务域草稿与账号边界)，包检视器可确认 Core 依赖。后续拟上线须绑定权威来源、业务键、命名能力和场景，通过接入验收及运行集合成员确认后，Harness 才用 `packageKey/scenarioKey` 取目录和上下文，并沿既有五种工具调用。草稿包或 AI 候选不会出现在运行目录。P1 活动集合仍固定 Core + ITSM；OA 仅做离线复用验收。

| 需求 | DSH 调用 | 呈现与约束 |
|---|---|---|
| 精确 / 列表 | `query_object`，`packageKey=itsm`，`type=Incident + id` 或 `function=query_incidents + params` 二选一 | 完整单号走 `get_incident`，未命中也不搜相似；列表走已登记条件 |
| 关系路径 | `traverse_graph` | 按场景许可逐跳展示来源、时间及未解析原因，不按姓名猜人 |
| 开放描述 | `semantic_search` 或通过 `query_object` 调已登记的 `find_similar_resolutions` | 仅引用核实过的候选，非同一事件；相似未解决可独立发起本人建单 |
| 复核证据 | `get_evidence` | 给出单号或知识 ID；没有依据不补写步骤 |
| 写入 | `execute_action`，`packageKey=itsm`，`action=create_incident` 或 `urge_incident` | 两个独立 L1 动作，必须预览并明确确认 |

1. 用户表示“仍未解决”只说明需求。补齐必填字段后生成一次业务请求的 `clientKey`，发送 `mode=preview`。展示目标、影响、脱敏参数、所用规则和依据，明确说明**尚未写入**。
2. 只有用户明确确认当前预览，客户端才携原场景、限定动作、参数、`clientKey` 和服务端 `confirmToken` 发送 `mode=submit`。令牌由受控客户端保管，禁止输出到对话、提示词或日志。用户取消则停止；内容变化需重新预览确认。
3. 已提交的请求只按[引擎 §4](./运行时引擎与适配器框架.md)核对原结果。不得把 RPC 成功、`preview_ok` 或用户口述当写入回执。

## 4. Resources（可选）

`onto://release/current`、`onto://types/{packageKey}/{localName}`、`onto://context/{scenarioKey}` 分别提供版本、类型与上下文。无 Resources 时走 REST，Pack 为 `POST /api/v1/context-packs`，不注册第六个工具。

## 5. 审计闭环

DSH 记录会话、工具请求引用、预览展示与用户确认事件；平台记录实际读写、集合、限定能力、规则、来源时间、证据和结果。以 `traceId` 关联，写操作另核 `clientKey`。不记原始凭据、确认令牌、未脱敏联系方式或模型内部推理。

## 6. 失败体验

| 返回 | DSH 行为 |
|---|---|
| `not_authorized` | 说明场景不允许，不试探其它动作 |
| `pending` + `missing` | 追问业务字段，不要求用户代填身份 |
| 状态冲突 / `stale_precondition` | 展示允许的实时 `rawStatus`，停止旧提交；口头确认不能覆盖关闭或未知状态 |
| `route=exact` | 转精确读，不展示相似列表 |
| `release_changed` | 旧预览未执行，刷新上下文，重新预览并再次征得明确确认 |
| `in_flight` / `unknown` 或提交响应丢失 | 告知处理中或结果待核实，保留原键，禁止自动重试、换键或换通道再写 |
| `adapter_not_ready` | 说明联调缺口，不暗中切换到样例 |

## 7. 验收

分别记录 `sample` 与 `live`：检查 `tools/list` 严格五名、同一登录身份的 REST/MCP 结果一致、确认令牌绑定当前账号、有人员编码的登录账号可本人建单、完整单号可精确查询和催办、切版旧令牌拒绝、未知零重发。现场成功还须有可追踪的真实新单回执；催办须另有原单记录与通知结果，薄 API 未核实则保持待验。
