# ITSM 钢研侠域样板与集成概要设计

状态：2026-12-19 P1 域样板设计，非实现或联调结论。以 [ADR-004](../05-adrs/ADR-004-可执行本体与联合版本.md) 为准。
平台主体见 [本体构建平台概要设计](./本体构建平台概要设计.md)；重心调整见 [设计方案再评估与优化](./设计方案再评估与优化.md)。  
场景步骤以 [需求细化矩阵](../01-requirements/需求细化矩阵.md) 第 6 节为准。本文不重复 Studio / 元模型教学。

> **定位**：ITSM 只证明「Domain 包 + Function/Action + 适配器」能接到真实系统；验收平台时以 PQ-\* 与 Studio 能力为准，本文件的 AQ-\* 是域回归用例。  
> 适配器字段级契约：[附录-ITSM适配器契约](../07-engineering/附录-ITSM适配器契约.md)。平台 API 勿与本文混淆。

## 1. 范围

P1 目标是在 Harness 中跑通下列路径。入口固定活动 `releaseSetId`（同标签 `core` + `itsm` 的确切 Release）；门户、REST、MCP、Context Pack、规则、证据、审计共用该集合。能力取集合登记与 Scenario 显式裁剪的交集。本期不按角色裁剪。

| 需求编号 | 能力 | 运行时元素 |
|---|---|---|
| Q-01 | 按单号查状态 | Function `get_incident` |
| Q-02 | 按条件查工单 | Function `query_incidents` |
| Q-03 | 运维问询 | Function `search_ops` + `semantic_search` |
| Q-04 | 相似历史方案 | Function `find_similar_resolutions` |
| A-01 | 提故障单 | Action `create_incident` |
| A-02 | 催办 | Action `urge_incident`（ITSM 新增薄 API） |
| S-01 | 关闭单与知识投影 | 定时/关闭事件同步 |

P1 不做：知识正文编辑、Camunda 编排、SLA 计算、自动分派、FAQ 入库、问题单与变更单的写 Action。问题单与变更单的类型可以不建；P1 工单对象只覆盖故障单。服务请求若与故障单共用「单号 + 状态」查询，走同一 Function，用 `ticketKind` 区分，不另建 Action。

现有 ITSM 代码（只作对接锚点，不在本阶段修改，除催办薄 API）：

- 建单：`deepseek/itsm项目/itsm-ops/itsm-woms/.../IncidentController.java` 的 `POST /order/incident` 与 `createIncident4Dify`
- 查单：`OrderController` / `OrderDetailServiceImpl.queryTicketInfo4Dify`
- 知识检索：`KnowledgeController` 的 ES 分页
- 分派：`AssignmentEngineImpl`（P2 才封装）

P1 做：上表七行。  
P1 不做：分派与 FAQ。  
验收一句：对话剧本覆盖 Q-01、Q-04、A-01、A-02，且写操作只打 ITSM。

## 2. 包与类型

命名空间：

- `https://omp.local/ontology/core#`
- `https://omp.local/ontology/itsm#`

`itsm` owl:imports `core`。

### 2.1 core（P1 最小集）

| 类 | 主键 | 属性 | 说明 |
|---|---|---|---|
| Employee | `employeeCode`（字符串，即 ITSM 用户 ID） | `name` | 全公司只此一类员工 |
| Organization | `orgCode` | `name` | 处理组或部门。P1 只保存对接需要的组 |

不在 `itsm` 中再建 Employee 或 Organization。编码仅允许可逆无损格式转换，保留前导零；目标 DTO 不能无损表达则阻断。以上是 Core 组织和员工，联合发布只要求这两类齐全。

### 2.2 itsm

| 类 | 用途 | 是否全量镜像 |
|---|---|---|
| Incident | `ticketNo` 标识故障单；`get_incident` 精确读，`query_incidents` 条件读 | 实时访问，不镜像 |
| IncidentProjection | 已关闭且有解决方案的故障单摘要 | 只投影这些单 |
| KnowledgeProjection | 知识标题与摘要 | 只投影可被问询引用的条目 |
| ConfigurationItem | CI 标识与名称 | 按 `ciId` 读取，不做 CMDB 全量 |
| SimilarityCandidate | 一次检索中的候选 | 不落成「同一事件」。可只存在于检索响应，不要求写入 OWL |

IncidentProjection 属性：

| 属性 | 含义 |
|---|---|
| `ticketNo` | ITSM 单号，身份的一部分 |
| `title` | 标题 |
| `symptom` | 现象描述 |
| `resolution` | 关闭说明 / 解决方案 |
| `rawStatus` | ITSM 原始状态码，原样保留 |
| `status` | 规范枚举：`closed`。P1 投影只有已关闭 |
| `closedAt` | 关闭时间 |
| `ciId` | 关联 CI，可空 |

关系：

| 关系 | 从 | 到 | 说明 |
|---|---|---|---|
| `reportedBy` | Incident | core:Employee | 按报告人编码解析 |
| `assignedTo` | Incident | core:Employee | 按实时处理人编码解析，只有姓名时未解析 |
| `worksIn` | core:Employee | core:Organization | 按员工所属 `orgCode` 解析 |
| `affects` | IncidentProjection | ConfigurationItem | 可空 |
| `citesKnowledge` | IncidentProjection | KnowledgeProjection | 工单关联了知识时 |

实例抽屉按 `Incident → assignedTo → Employee → worksIn → Organization` 核对。对象绑定只读 get/list Function；RelationBinding 声明方向、基数及 `key` / `function` / `projection`。逐跳给出事实来源、时间和证据。`defined` 不等于 `bound`，执行核对通过才记 `verified`；`sample` 与 `live` 分记。处理人编码真接口待确认，缺编码说明原因，不能按姓名猜人或宣称没有处理人。

进行中工单不建投影个体。查询进行中状态时直接返回 ITSM JSON，不伪装成 OWL 个体。

P1 做：以上类型。  
P1 不做：变更单、问题单、催办记录进 OWL（催办记录在 ITSM）。  
验收一句：模型能回答 AQ-1 至 AQ-6，且没有多余的工单子类。

## 3. Function 与 Action

两项写动作均为 L1，**必须预览并明确确认**。`clientKey` 是请求层必填幂等键，`operatorId` 由服务端从可信身份注入，均非业务 `params`。预览只读，展示命名 BusinessRule、判定原因、事实来源、时间、证据及版本。关键事实不足不放行。

提交先查同主体同请求的已有结果；新执行须验证一次性 `confirmToken`（本人、限定动作、目标、参数摘要、`releaseSetId`）与实时前置。切版返回 `rejected/release_changed`，切回也须重新预览确认。审计不可用不写；成功、拒绝、失败与 `unknown` 均追加脱敏审计，结果不明不自动重试。

### 3.1 get_incident

- 只读。参数：`ticketNo`（完整单号，字符串，保留前导零）。
- 行为：请求 ITSM 实时详情。不查向量索引。
- 返回：`ticketNo`、`rawStatus`、`statusLabel`、`assigneeName`、`summary`。缺字段则该字段为 null，并带 `missing: ["字段名"]`。
- 404：`found: false`。禁止返回相似单。
- 本期不按角色裁剪。适配器把当前账号 `employeeCode` 传给 ITSM。

### 3.2 query_incidents

- 只读。参数：`scope` = `mine` 或 `group`，可选 `statusLabel`。本期不按角色固定范围。
- 空列表：`items: []`，`complete: true`。这表示没查到，不表示世界上没有工单。

### 3.3 find_similar_resolutions

- 只读。参数：`text`，可选 `topK`（默认 5）。
- 若 `text` 匹配完整单号模式：不查索引，改为调用 `get_incident`，并在结果中 `route: "exact"`。
- 否则查向量索引，再按单号向 ITSM 回读解决方案字段（防止投影过期）。回读失败的候选丢弃，不把过期摘录当依据。
- 返回候选：`ticketNo`、`score`、`resolution`、`knowledgeId`、`aboveThreshold`。
- 不写 OWL，不建单。

阈值放在已发布配置 `similar.threshold`，初值 0.75，可改配置后重新发布。低于阈值的候选 `aboveThreshold: false`，Harness 不得把它们说成「已有确定方案」。

### 3.4 search_ops

- 只读。参数：`text`。
- 在知识投影与关闭单投影上检索，规则同 3.3 的证据要求。
- 返回知识摘要和可回读的关闭单解决方案。

### 3.5 create_incident

- Action。当前登录账号有 `employeeCode` 即可为本人建单，拒绝代填报告人。缺编码不能提交。
- 参数：`title`、`description`、`contact` 非空，可选 `ciId`、`similarCandidateIds`。缺必填则待补充，不调用 ITSM。
- 确认后调用 `POST /order/incident/createIncident4Dify`，成功取 `number` 为新 `ticketNo`。候选单号只作参考，不重开历史单。

- 不因为「没有先调用相似检索」而拒绝。
- 相同 `clientKey` 已成功过：返回原 `ticketNo`，不再 POST。

### 3.6 urge_incident

- Action。本期不按角色裁剪。
- 参数：`ticketNo`。
- 前置：`get_incident` 实时确认故障单存在且为 `open` 或 `pending`。已关闭、状态未知或服务请求均拒绝。用户说法与实时冲突则暂停，不写。
- 提交前按本人和单号原子占用 30 分钟窗口，并发只放行一次，再调用第 4.2 节拟增 API。
- 重复 `clientKey`：返回第一次结果。

能力登记（本期不按角色裁剪）：

| 名称 | 业务边界 |
|---|---|
| get_incident | 完整单号精确读取 |
| query_incidents | 列表查询；`selfList` 不得返回服务账号自己的单 |
| find_similar_resolutions | 回源有效的历史候选 |
| search_ops | 知识摘要与可回读关闭方案 |
| create_incident | 本人建单，须预览确认 |
| urge_incident | 原单存在、可催状态与间隔 |

P1 做：本节全部 Function 与 Action。  
P1 不做：`auto_assign`、会写库的 `diagnose_then_create`。  
验收一句：预览和拒绝均无业务写；写超时不得宣称成功或断言未写。

## 4. ITSM 接口

### 4.1 接口锚点（拟复用，实际字段需联调）

| 用途 | 方法与路径 | 平台侧 |
|---|---|---|
| 建故障单 | `POST /order/incident/createIncident4Dify` | `create_incident` |
| 查状态 | `GET /api/order/queryTicketInfo4Dify` | `get_incident` |
| 我的工单 | `GET /api/ticket/selfList` 或现有「我创建」分页 | `query_incidents` |
| 知识检索 | `GET /kb/knowledge/knowledgeEs/page` | 投影任务与 `search_ops` 回读 |

适配器配置：`ITSM_BASE_URL`、服务账号令牌、超时（读 5 秒，写 15 秒）。令牌不进 OWL、不进审计参数摘要。

字段映射（建单）：

| 平台参数 | ITSM 字段 | 备注 |
|---|---|---|
| title | `shortDescription` | 1–160 字 |
| description | `description` | 1–2000 字 |
| contact | 追加到 `description` | 必填；可另附候选单号，`ciId` 不传现有 DTO |
| 服务端 `operatorId` | `createdBy` 与 `reporterBy` | 同一 `employeeCode`，不使用机器人身份 |
| `clientKey` | `externalId` | UUID |

查单映射：

| ITSM 返回 | 平台返回 |
|---|---|
| 单号 | `ticketNo` |
| 状态原文 | `rawStatus` 与 `statusLabel` |
| 处理人 | `assigneeName` |
| 简要描述 | `summary` |

状态规范枚举 P1 只区分：`open`、`pending`、`closed`。映射表放在适配器配置。映射不上时保留 `rawStatus`，`status` 置空，并在响应里 `statusMapped: false`。不得把未知状态显示成已关闭。

### 4.2 催办薄 API（P1 要在 ITSM 新增）

`POST /order/incident/{ticketNo}/urge`

请求：

```json
{ "operatorId": "000123", "clientKey": "uuid" }
```

行为：

1. 单不存在、状态未知、已关闭或越权：4xx，不通知
2. 同一 `clientKey` 已处理：返回第一次的结果，次数不增加
3. 同一用户对同一单在 30 分钟内再次催办：4xx，次数不增加
4. 成功：催办次数加一，记录时间与操作者，按现有短信或待办通道通知当前处理人

响应：`ticketNo`、`urgeCount`、`notified: true|false`。通知失败时次数仍然加一，`notified: false`，便于追查。平台把该结果写入审计。

不在本体里保存催办次数。用户再问「催了几次」时实时读 ITSM（若详情接口尚未返回次数，催办 API 的响应即为依据；详情接口补充次数字段放到详细设计）。

P1 做：复用建单/查单/知识检索，并新增催办 API。  
P1 不做：改 Camunda 流程。  
验收一句：重复 `clientKey` 与 30 分钟内重复催办都不会把次数加两次。

## 5. 同步

方向只有两条。

**ITSM → 平台（投影）**

触发：定时（默认 10 分钟）加手工同步。仅限已解决或关闭（原状态 4/5，排除取消）且 `closeNotes` 非空的故障单，以及已发布知识的标题与摘要。

步骤：按单号或知识 ID 分别 upsert 投影与向量。源系统已删除或撤回的知识：投影标 `withdrawn`，检索时跳过。同步失败不删除上一批成功的投影。

**平台 → ITSM（写）**

只有 `create_incident` 与 `urge_incident`。不把 OWL 编辑回写成工单字段。

查状态永远走第 4.1 节实时接口。投影上的 `rawStatus` 只表示关闭当时的值。

P1 做：本节同步。  
P1 不做：工单每次变更都增量写 OWL。  
验收一句：刚创建、尚未关闭的单能被 `get_incident` 查到，但 `semantic_search` 查不到它的「解决方案」。

## 6. Harness 剧本

工具名使用平台概要设计中的五个 MCP 工具。下面用 Function/Action 名表示引擎内部调用。

### 剧本 1 精确查单

用户：「GZ00000086 到哪一步了？」  
期望：`query_object` → `get_incident`。无 `semantic_search`。  
通过：回答含 ITSM 返回的状态原文。单不存在时回答未找到，且无其他单号。

### 剧本 2 相似后不建单

用户：「VPN 连上后立刻断开。」  
期望：`semantic_search` 或只读 Function，返回高分候选及单号。用户说「可以了，不用建单。」  
通过：无 `create_incident`。审计有一条自助结束。回答中的步骤都能在候选 `resolution` 里找到。

### 剧本 3 相似后仍建单

接剧本 2，用户说「还是不行，帮我建单。」并给出联系方式。  
期望：「未解决」不是写入确认。`execute_action` 先预览 `create_incident`，可带候选单号；再次明确确认才提交。  
通过：ITSM 出现新单号，不重开历史单。

### 剧本 4 催办

用户：「催一下 GZ00000086。」  
期望：先 `get_incident`，符合前置才预览 `urge_incident`，确认后重查再提交。  
通过：ITSM 催办次数加一。已关闭则次数不变，回答说明已关闭。

### 剧本 5 场景门禁

在本人报障场景尝试催办应被拒绝；缺人员编码提交建单也被拒绝。  
通过：平台拒绝，ITSM 无对应请求。

P1 做：五个剧本作为联调清单。  
P1 不做：自动化评测平台。  
另验条件查询范围、问询证据与 Core 复用，AQ-1～AQ-6 均须有现场证据。催办须核对原单记录和通知，`notified: false` 不能验为已通知；stub 不计实证。

## 7. P2 边界

| 项 | 做法 |
|---|---|
| 自动分派 | Action `auto_assign` 调用现有 `AssignmentEngineImpl` / DMN。规则仍在 ITSM。失败不在本体里改处理人 |
| FAQ | 任务生成候选：现象聚类结果、是否已有知识 ID。人在 ITSM 知识页确认后才调用知识创建接口。未确认的候选不进 `search_ops` |

P1 做：在详细设计里预留 Action 名，不实现。  
P1 不做：P2 功能的接口开发。  
验收一句：P1 发布包里没有 `auto_assign` 的可执行适配器。

## 8. 契约已展开的位置

字段与状态见 [适配器契约](../07-engineering/附录-ITSM适配器契约.md)，平台登记、业务验证和发布见 [P1 接口契约](../07-engineering/P1接口契约.md)。身份透传、处理人编码、催办薄 API、`selfList` 与 `closeNotes` 路径见 [待确认清单](./待确认与后续细设清单.md)，不得将设计示例当成现场已支持。
