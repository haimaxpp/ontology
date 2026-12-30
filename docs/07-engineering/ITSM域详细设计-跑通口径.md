# ITSM 域详细设计（跑通口径）

P1 首个 Domain 样板，按 [ADR-004](../05-adrs/ADR-004-可执行本体与联合版本.md) 与 [需求矩阵 §6](../01-requirements/需求细化矩阵.md) 验收 Q-01～Q-04、A-01、A-02、S-01 和 AQ-1～AQ-6。以下是目标，不是 S0 联调结论。真实传输字段见[适配器附录](./附录-ITSM适配器契约.md)。运维域对象、真实表和单号见 [ITSM 真实本体与数据设计](./ITSM真实本体与数据设计.md)。

## 1. 实例路径与事实来源

`itsm` imports `core`。线上从活动 `releaseSetId` 指向的同标签两包读取固定修订，Scenario 随成员声明，不单独在线发布。员工、组织只在 Core 定义一次。对象 get/list 均须显式绑定已登记只读 Function，不能仅凭类型名推断可查。

| 对象及业务键 | 访问方式与权威来源 | 不可用时 |
|---|---|---|
| `itsm:Incident.ticketNo` | `get_incident` 精确读、`query_incidents` 条件读，当前状态以 ITSM 实时响应为准 | 未找到或未接通分别说明，不转相似 |
| `core:Employee.employeeCode` | 人员权威源按字符串编码读取；ITSM 用户 ID 与人员编码同码 | 缺码未解析，禁止姓名匹配 |
| `core:Organization.orgCode` | 按员工所属组织编码读组织权威源 | 无可信组织键时停止，不能拿处理组名当键 |
| `itsm:IncidentProjection.ticketNo` | 已解决或关闭且有 `closeNotes` 的允许摘要；保留采集时间，候选须回读 | 投影或回读不可用不输出未经证实的方案 |
| `itsm:KnowledgeProjection.knowledgeId` | 已发布知识标题与摘要，撤回即排除 | 不引已撤回证据 |
| `itsm:ConfigurationItem.ciId` | 仅按场景从来源取必要 CI 字段，不全量镜像 | 区分缺绑定与确无关联，不能据此向建单 DTO 增加字段 |

**PQ-7**：在实例抽屉从 `Incident` 沿 `assignedTo`（N:1）以可信处理人编码查 `Employee`，再沿 `worksIn`（N:1）以所属组织编码查 `Organization`。两跳以 `key` 等值关联为例；若改用 `function` 或 `projection` 需另登只读函数或带时效的投影绑定，不能在运行中猜测替换。逐跳展示键、来源、时间、证据、环境、绑定修订与 `traceId`。

仅有定义为 `defined`，契约与依赖检查通过为 `bound`，实际执行核对通过才为 `verified`。`sample` 可使用受控编码；`live` 若只有 `data.assignmentTo` 姓名，应止于首跳并显示“缺处理人编码”，不表示无人处理。`reportedBy` 也须实际报告人编码，不能用当前查看者补齐。处理人稳定码的真实字段仍待联调。

## 2. 登记与能力

`packageKey=itsm`；下列 `name` 为包内本地名。F 是只读 Function，A 是 L1 Action。本期暂不引入角色与权限模型；能力受已发布登记、场景和源端事实约束。

| name | 种 | 适配器 | 业务边界 |
|---|---|---|---|
| `get_incident` | F | `itsm.get_incident` | 完整单号精确读取 |
| `query_incidents` | F | `itsm.query_incidents` | 列出已接通范围的工单 |
| `find_similar_resolutions` | F | `itsm.find_similar` | 回源有效的历史摘要 |
| `search_ops` | F | `itsm.search_ops` | 知识摘要 |
| `create_incident` | A | `itsm.create_incident` | 当前账号报告人编码，预览确认后提交 |
| `urge_incident` | A | `itsm.urge_incident` | 原单存在、可催状态、间隔 30 分钟 |

建单使用当前登录账号的 `employeeCode`。`operatorId=employeeCode` 由服务端传递，源 `createdBy`、`reporterBy` 仅在可无损转为 Long 时写入。客户端不能代填报告人。缺编码不能提交。

### 2.1 业务判断与确认

SHACL 检查形状，参数 Schema 校验输入，命名 BusinessRule 判定业务条件。以下为样板规则语义，不是新增源 API：

| 规则 | 事实与来源 | 判定 |
|---|---|---|
| 建单资料齐备 | 预览和提交参数 `title`、`description`、`contact` 的非空性 | 缺项 `pending + missing`，不记录联系方式原文 |
| 允许催办 | `get_incident` 实时返回的故障单存在性、原始与规范状态、映射质量 | 仅已知 `open` / `pending` 故障单可继续；不存在、已关闭、类型不符或未知均不写 |

规则返回所用修订、事实来源和时间、判定、`reason` 与证据。L1 必须 `preview`（可只读回源，零业务写）→ 展示影响并明确确认 → `submit`。先识别同主体同请求的 `clientKey` 已有结果；新执行才校验一次性 `confirmToken` 绑定的本人、场景、包限定动作、目标、键、参数摘要、`releaseSetId` 及代次，并重验实时前置。详见[引擎 §4](./运行时引擎与适配器框架.md)。

## 3. 剧本与调用链

| 编号 | 目标与操作 | 现场验收要点 |
|---|---|---|
| Q-01 | `query_object`，`type=Incident + id` → `get_incident` → `queryTicketInfo4Dify` | 保留单号前导零、`rawStatus`；查无也不附相似结果 |
| Q-02 | `query_object`，`function=query_incidents + params`，与精确分支互斥 | `selfList` 读登录态，分页待核；不得返回机器人的单或假空列表 |
| Q-03 | `semantic_search` / `search_ops` → 单号或知识 ID → `get_evidence` | 证据可回读；不编写无依据步骤 |
| Q-04 | 无精确单号时读 `find_similar_resolutions` | 回读有效候选，非 `sameAs`；已解决则记录自助结束，不调写动作 |
| A-01 | 未解决且用户提出建单，或直接本人建单 → 独立 `create_incident` | 可带 `similarCandidateIds`。未解决不等于同意写入；确认后源返回新 `number`，不重开旧单 |
| A-02 | `urge_incident` 预览及提交均重查原单 | 同人同单 30 分钟原子租约，确定成功须核对原单记录、计次与通知；薄 API 待核实 |
| S-01 | 按发布规格同步关闭摘要与知识摘要，默认 10 分钟 | 故障状态码 4/5 且 `closeNotes` 非空；详情路径待核。剔除联系方式、撤回和失效数据；不得据投影判当前状态 |

## 4. 配置与现场缺口

`ITSM_BASE_URL`、`ITSM_TOKEN` 由受控环境提供；建单默认配置 `ITSM_DEFAULT_CATEGORY=咨询`、`ITSM_DEFAULT_IMPACT=3`、`ITSM_DEFAULT_URGENCY=3`、`ITSM_DEFAULT_CHANNEL=AI`。`ITSM_URGE_MODE=stub|live` 与 `ITSM_SELFLIST_OPERATOR_PARAM=true|false` 仅为适配器配置占位，不证明接口存在或支持参数。

**T-ITSM**：处理人稳定编码、`selfList`、`closeNotes` 回读、催办薄 API。**T-ID**：Harness 鉴权系统就绪后的逐用户透传。门户本期用本地登录，不按角色裁剪。未满足的能力在 `live` 明示阻断原因，不切换到 stub。记录样例、发布门禁和现场回归三种独立结果。

## 5. 失败与人审

| 情况 | 行为 |
|---|---|
| 缺编码 / 伪填报告人 | 拒绝，不调源写 |
| 口述与可催状态冲突 | `pending`，展示允许的 `rawStatus` 并澄清，不能覆盖禁止状态 |
| 预览后已关闭 / 已换版 | `rejected/stale_precondition` 或 `rejected/release_changed`，旧确认不得执行 |
| 确认已计次但 `notified:false` | 如实报告通知失败，不再次催办补偿 |
| 超时、断连、无法判断是否生效的 5xx | `unknown`，只核对，禁止自动重试或换键重发 |

## 6. 验收清单（非完成声明）

- [ ] AQ-1：核对实时状态与源取数时间，投影不能替代。
- [ ] AQ-2：相似候选有证据单号，非同一事件。
- [ ] AQ-3：有人员编码的登录账号明确确认后，真实 ITSM 仅新增一张本人单。
- [ ] AQ-4：真实原单记录、催办次数与通知均可核实；并发同键不重复，未知不重发。
- [ ] AQ-5：建议可追溯到单号或知识 ID。
- [ ] AQ-6：仅复用 Core 员工；缺处理人编码可解释。各项分别留存 `sample` / `live`、集合、时间、证据和 `traceId`。
