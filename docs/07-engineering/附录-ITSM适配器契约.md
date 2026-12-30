# 附录：ITSM 适配器契约

状态：Domain 样板附录（从原 P1 契约拆出）。  
平台主契约见 [P1接口契约](./P1接口契约.md)。  
上游：[ITSM 钢研侠域样板与集成概要设计](../02-architecture/ITSM钢研侠域样板与集成概要设计.md)。

> 本文**不是** Studio 门户字段来源。门户以平台契约与 [Studio交互与画布模型](./Studio交互与画布模型.md) 为准。

下列为**源代码锚点**，不等于当前环境已经联调。源 HTTP 字段保留原名与类型；平台示例只展示统一信封内的 `data`。第 7 节薄 API 属于待确认提案，其余未证实能力也不能计 `live`。平台调用用 `packageKey=itsm` 限定 `name`，`scenarioKey` 经服务端校验；入口固定 `releaseSetId`，不把版本或 `confirmToken` 直接塞入 ITSM 请求。

- 建单体：`IncidentExternalCreationVO`（`createIncident4Dify`）
- 查单体：`QueryTicketInfoCondition.number`，返回见 `OrderDetailServiceImpl.queryTicketInfo4Dify`
- 故障状态常量：`OrderInstanceConstants.IncidentStatus`
- 关闭说明：`BaseOrderInstanceVO.closeNotes`
- 知识检索：`SearchKnowEsVO.searchContent`，`GET /kb/knowledge/knowledgeEs/page`
- 我的工单：`GET /api/ticket/selfList`

## 1. 状态映射

故障单 `status` 为整数。平台对外同时给原始值和规范值。

| ITSM `status` | `statusLabel`（与现网查询文案一致） | 平台 `status` | 可否催办 | 可否进入相似投影 |
|---|---|---|---|---|
| 1 | 新建 | `open` | 可以 | 否 |
| 2 | 处理中 | `open` | 可以 | 否 |
| 3 | 搁置中 | `pending` | 可以 | 否 |
| 4 | 已解决 | `closed` | 否 | 仅当 `closeNotes` 非空 |
| 5 | 关闭 | `closed` | 否 | 仅当 `closeNotes` 非空 |
| 6 | 取消 | `closed` | 否 | 否 |
| 其他 | 空 | 空，`statusMapped: false` | 否 | 否 |

`queryTicketInfo4Dify` 今天把状态覆盖成中文 `status`，不再返回整数。适配器解析中文标签。标签不在上表时：`rawStatus` 存原文，`status` 为空，`statusMapped` 为 false。不得把未知标签当成已关闭。

服务请求（类型 `FW`）若从同一查询接口返回，P1 只读不写。其中文状态单独映射：新建→`open`，审批中/实施中/验证中→`open`，关闭→`closed`。P1 不为服务请求提供建单和催办。

## 2. 建单 `create_incident`

有人员编码的登录账号可为本人建单，无须先查相似或提供候选。缺编码不能提交。本期不按角色裁剪查询或催办。

平台调用由三部分组成：`params` 仅接受 `title`、`description`、`contact`、`similarCandidateIds`、`ciId`；`clientKey` 属于 Action 请求顶层；`operatorId` 仅来自服务端上下文。拒绝客户端代填 `operatorId`、`createdBy`、`reporterBy`。L1 必须预览、展示影响、明确确认后提交。

| 字段 | 必填 | 约束 | 写入 ITSM |
|---|---|---|---|
| `title` | 是 | 1–160 字 | `shortDescription` |
| `description` | 是 | 1–2000 字 | `description` |
| `contact` | 是 | 电话或邮箱，平台校验非空 | 不进 ITSM 必填列；拼进 `description` 末尾一行 `联系方式：{contact}` |
| `operatorId` | 服务端必需 | 字符串 `employeeCode`，就是 ITSM 用户 ID | `createdBy` 与 `reporterBy` 均要求 Long，仅边界无损转换 |
| `clientKey` | 是 | UUID | `externalId` |
| `similarCandidateIds` | 否 | 单号数组 | 不进建单必填列；有值时追加到 `description`：`相似历史：GZ…` |
| `ciId` | 否 | 字符串 | P1 不传。现有 Dify 建单体没有 CI 字段 |

`employeeCode` 必须在 Long 范围内且转回十进制字符串与原值逐字一致，如 `"10001"` → `10001`；前导零丢失、溢出、非数字等不能无损传递时拒绝调用，记录接入缺口，不改编码、不建映射。`similarCandidateIds` 仅允许引用本人有权查看的候选，不得作为代查入口。

适配器固定补齐 ITSM 的其余必填项（对话场景没有这些信息，用配置，不让用户在对话里填）：

| ITSM 字段 | P1 固定值 | 配置键 |
|---|---|---|
| `category` | 由实施配置，默认 `咨询` | `ITSM_DEFAULT_CATEGORY` |
| `impact` | `3` | `ITSM_DEFAULT_IMPACT` |
| `urgency` | `3` | `ITSM_DEFAULT_URGENCY` |
| `channel` | `AI` | `ITSM_DEFAULT_CHANNEL` |

`impact`、`urgency` 必须是 ITSM 能解析成整数的字符串。`defaultValue` 会据此算优先级，VIP 报告人会被 ITSM 提为最高优先级。平台不传 `priority`。

调用：

```http
POST {ITSM_BASE_URL}/order/incident/createIncident4Dify
Content-Type: application/json
token: {服务账号}
```

```json
{
  "category": "咨询",
  "shortDescription": "VPN 连上后立刻断开",
  "description": "VPN 连上后立刻断开\n联系方式：13800000000\n相似历史：GZ00000021",
  "impact": "3",
  "urgency": "3",
  "createdBy": 10001,
  "reporterBy": 10001,
  "channel": "AI",
  "externalId": "8f1c0b2e-3d4a-4c5b-9e6f-001122334455"
}
```

成功时响应体为工单对象，读取 `number` 作为 `ticketNo`。`number` 由 ITSM 在 `defaultValue` 里生成。

平台返回：

```json
{
  "outcome": "executed",
  "ticketNo": "GZ00000086",
  "clientKey": "8f1c0b2e-3d4a-4c5b-9e6f-001122334455"
}
```

预览缺 `title`、`description` 或 `contact`（以下为缺联系方式的示例）：

```json
{
  "outcome": "pending",
  "missing": ["contact"],
  "ticketNo": null
}
```

本例 `pending` 不发 ITSM HTTP、不发确认令牌；缺可信人员编码直接拒绝，不能追问让用户代填。`operatorId` 不存在、ITSM 在 `getUserInfoByUserId` 明确拒绝时记 `rejected`。写后缺 `number` 且无法确认结果时记 `unknown`。`externalId` 传值不证明源系统已按键去重或支持查回执；不得自动重发。

建单与催办统一按[引擎 §4](./运行时引擎与适配器框架.md)：同一主体、包、动作和 `clientKey` 先鉴别原请求，摘要相同时只返回已有状态/原回执；换版不释放键。新执行校验绑定 `releaseSetId` 及代次的 `confirmToken`，重验本人和实时前置；`release_changed` 重做预览确认。

## 3. 查单 `get_incident`

```http
GET {ITSM_BASE_URL}/api/order/queryTicketInfo4Dify?number={ticketNo}
```

`number` 原样传递，不去掉前导零，不改成别的单号。

ITSM 现网形态：

| 现网字段 | 平台字段 |
|---|---|
| `code` = `0` | `found: false`，`message` 原样 |
| `code` = `1` | `found: true` |
| `data.number` | `ticketNo` |
| `data.status`（中文） | `rawStatus`，再映射为 `status` |
| `data.assignmentTo`（姓名，可能没有） | `assigneeName`，没有则为 null |
| `data.shortDescription` | `summary` |
| `data.createDate` | `createdAt` |
| `data.message` | `slaHint`，只展示，不当作催办已执行 |
| `data.slaStage` | `slaStage`，只展示 |

平台返回示例：

```json
{
  "found": true,
  "ticketNo": "GZ00000086",
  "rawStatus": "处理中",
  "status": "open",
  "statusMapped": true,
  "assigneeName": "李四",
  "summary": "VPN 连上后立刻断开",
  "createdAt": "2026-12-17 09:12:00",
  "slaHint": "",
  "slaStage": "1"
}
```

未找到：

```json
{ "found": false, "ticketNo": "GZ00000086", "message": "未找到工单：GZ00000086" }
```

此响应禁止附带相似候选。`data.assignmentTo` 只能展示姓名，不是员工键。**处理人稳定码返回仍待确认**；平台预留可空 `assigneeEmployeeCode`，仅映射证实的源字段，不假定已返回。缺码时 `assignedTo` 未解析并说明原因，不按姓名、当前用户或报告人补齐。后续只有可信同码才能沿 `core:Employee.employeeCode` → `worksIn` → `core:Organization.orgCode` 继续。

## 4. 条件查询 `query_incidents`

```http
GET {ITSM_BASE_URL}/api/ticket/selfList
```

`selfList` 当前按登录态取“我的工单”。能否透传终端登录态、是否需源端增加可选 `operatorId`、筛选与分页怎样映射均待联调；不能假定支持代查参数。无法证明登录态列表接通时返回 `adapter_not_ready`，不得取服务账号的单或用空数组掩盖未接通。

平台通过 `query_object` 的 `packageKey=itsm`、`function=query_incidents`、`params` 调用。业务入参 `scope`、可选 `statusLabel`；`operatorId` 由可信上下文注入，不是用户输入。本期不按角色固定 `mine` 或拒绝 `group`；现场能否透传登录态仍待联调。

平台返回 `items[]`，每项只有 `ticketNo`、`rawStatus`、`status`、`summary`。仅成功完成查询后才能用 `items: []`、`complete: true` 表示本次无命中。

## 5. 相似检索 `find_similar_resolutions`

业务入参：`text`、`topK`（默认 5）。`operatorId` 来自可信上下文。本期不按角色裁剪候选。

单号判定：整段文本去掉空白后匹配 `^(INC|GZ)-[0-9A-Za-z-]+$` 时走 `get_incident`，响应 `route: "exact"`，`candidates` 为空。不要用相似度去「纠正」单号。

否则：

1. 只查兼容投影批次，检索字段按白名单取 `ticketNo`、`title`、脱敏 `symptom`、由 `closeNotes` 派生的允许摘要及 `knowledgeId`，不索引原始联系方式。
2. 对每条命中回读 ITSM 关闭说明。`BaseOrderInstanceVO.closeNotes` 是字段锚点；`GET /order/incident/{id}` 或按单号的详情仅是待查候选，**返回路径、ID 取得方式与字段可用性未证实**。不能把 Dify 的 `message`（超时加急文案）当解决方案。
3. `closeNotes` 为空或回读失败则丢弃该候选；整条详情能力未就绪须明确报告 `adapter_not_ready`，不能宣称无候选。
4. 分数使用余弦相似度，阈值 `similar.threshold` 默认 `0.75`。

响应：

```json
{
  "route": "similar",
  "threshold": 0.75,
  "candidates": [
    {
      "ticketNo": "GZ00000021",
      "score": 0.82,
      "aboveThreshold": true,
      "resolution": "重启 VPN 客户端后重连",
      "knowledgeId": "KB-18"
    }
  ]
}
```

无候选：`candidates: []`，`route: "similar"`。这不是建单失败。

## 6. 运维问询 `search_ops`

业务入参 `text`；适配器所需 `operatorId` 从当前登录账号取得。

- 可返回知识摘要和关闭单 `resolution`。
- 知识索引：调用 `GET /kb/knowledge/knowledgeEs/page?searchContent={text}&pageNum=1&pageSize=5`。返回 `knowledgeId`、`title`、`summary`。

无命中时 `items: []`。回答侧不得补充索引外的步骤。

## 7. 催办 `urge_incident`

**T-ITSM：下列薄 API 为拟议契约，不是已存在的源端点。** 方法、路径、`operatorId` 类型、幂等、回执和通知均待联调。`params` 只有 `ticketNo`，`clientKey` 由调用封套携带，`operatorId` 服务端注入。未就绪时现场调用明确不可用，不能模拟成功。

1. 预览与新提交都只读 `get_incident` 取实时事实。本期不按角色核验本人或运维范围。
2. 预览时 `found:false` → `rejected/not_found`；非故障单、`closed` 或 `statusMapped:false` → `rejected/not_open`。只有明确映射到 `open` / `pending` 的故障单才满足状态规则。缺关键事实不放行。
3. 用户口述与可催状态冲突时 `pending`，显示允许的 `rawStatus`，澄清后重新预览。口头坚持不能覆盖已关闭或未知状态。提交时前置变化 `rejected/stale_precondition`。
4. 用户明确确认，令牌与幂等检查、租约占位通过后才可调用一次。候选传输示例：

```http
POST {ITSM_BASE_URL}/order/incident/{ticketNo}/urge
```

```json
{ "operatorId": 10001, "clientKey": "uuid" }
```

平台在发出催办写请求之前，对 `(operatorId, ticketNo)` 做 30 分钟窗口的原子占位（`urge_lease` 主键 + 事务内比较 `until_at`）。占位失败 → `rejected/urge_throttled`，不发催办写请求。两个并发请求不能同时通过这段判断。

源端验收目标：已关闭返回 4xx；同一 `clientKey` 不重复加次；同一 `operatorId` + 单号 30 分钟内重复催办返回 4xx；成功则原单次数加一并通知当前处理人。若已记次但 `notified:false`，必须如实呈现未通知，不能通过再催一次补偿。结果未知只核对。

平台成功响应：

```json
{
  "outcome": "executed",
  "ticketNo": "GZ00000086",
  "urgeCount": 2,
  "notified": true
}
```

## 8. 投影任务

只拉取故障单中 `status` 为 4 或 5 且 `closeNotes` 非空的记录。

投影目标映射如下；索引只取获准检索字段，不完整复制记录。标题、描述和解决方案须先去除联系方式等敏感内容，无法可靠清洗则不入索引。

| 来源 | 投影 |
|---|---|
| `number` | `ticketNo` |
| `shortDescription` | `title` 与检索用 `symptom` 的标题部分 |
| `description` | `symptom` |
| `closeNotes` | `resolution` |
| `status` 整数 | `rawStatus` 与 `status=closed` |
| `closeDate` | `closedAt` |

知识投影来自知识分页：`searchContent` 为空、按更新时间倒序分页扫。保存知识 ID、标题、摘要。撤回或删除后再同步时标记 `withdrawn`，检索跳过。

同步周期默认 10 分钟。失败保留上一批。

## 9. 域能力登记名（挂在平台 Action/Function 上）

| 种类 | 名称 | 适配器 |
|---|---|---|
| Function | `get_incident` | `itsm.get_incident` |
| Function | `query_incidents` | `itsm.query_incidents` |
| Function | `find_similar_resolutions` | `itsm.find_similar` |
| Function | `search_ops` | `itsm.search_ops` |
| Action | `create_incident` | `itsm.create_incident` |
| Action | `urge_incident` | `itsm.urge_incident` |

`similar.threshold` 默认 `0.75`，放在已发布域配置中。

## 10. 仍留给实现的项

- 服务账号令牌存放、轮换与终端用户身份透传。门户本期本地登录；Harness 鉴权系统就绪后再对接。
- 处理人稳定编码、`selfList` 及分页、`closeNotes` 权威读取路径、催办薄 API 的真实请求响应及副作用。不得从本文示例推定联调完成。
- Embedding 网关按 ADR-003 配置，实际可达性、向量维度与索引兼容性须验证。

第 2–7 节区分平台字段、上下文和源传输示例。每项用 `sample` / `live` 分记证据、时间、集合与 `traceId`；真实接口差异经契约评审后更新，不用 stub 冒充实证。
