# OntoCore P1 新版设计差量实施计划与交接台账

> **For agentic workers:** Use `superpowers:subagent-driven-development` or `superpowers:executing-plans` when available; otherwise execute the numbered tasks and checkpoints directly. Steps use `- [ ]` for tracking. 本页不授权自行开分支、提交、推送、接现场或启动多 Agent 并行。

**Goal:** 在既有 P1 底座上交付九入口及「选表建模 → 修复漂移 → 联合发布 → 安全查询 → 证据追溯」闭环，任何时刻换 Agent 都能从磁盘继续。

**Architecture:** PostgreSQL 草稿是编辑权威；目录快照只存元数据。校验后冻结 Core + ITSM 不可变制品，显式切换同一个活动 ReleaseSet。REST/MCP 共用运行引擎，使用活动路由；中台实例读取和业务 API 写入完全分开。

**Tech Stack:** Python 3.12 / FastAPI / pytest / Psycopg 3 / PostgreSQL 16 / MinIO；Vue Vben Admin 5.x / Ant Design Vue / Pinia / AntV X6 / pnpm ≥11 / Playwright。继续用现有脚手架，不把原型代码搬入生产。

---

<a id="resume"></a>

## 0. 从这里接手

| 项 | 最新接手点 |
|---|---|
| 更新时间 / 状态 | 2026-12-30 · P1 九入口复走读、B4 及 F1 验收中。 |
| 工作树基线 | `C:/AsiaInfo/omp/本体/gyx-ontology`，`main@e56536a`。保留既有未提交改动，无新提交。 |
| 已做 / 已核对 | 本轮 B1 157 过、142 跳过；人员语义 API/SQL 本机单测与旧键兼容通过。挂载 27 过、Node 12 过；离线规则 47 过（仅原型模块覆盖率）。上轮 F1、版本恢复和 768px 定向 Chrome 通过；本轮 C 已执行至修复发布后 SQL 恢复，末尾选择器修正后待完整重跑。 |
| 下一项 / 阻塞 | 定向 PG 6 过、上次 B3 通过。8787 Windows 保留端口已改由 B4 fixture 绑定系统分配的本机端口；端口测试 2 过。Chrome `b4yld9tza` 正按 C → F1 → studio 执行。P1-14 现场连接、真实模型与 Harness 未获授权。 |
| 下一条命令 | 不重复启动 `b4yld9tza`。回执后按 §3 复验 B3；Chrome 全绿后按 §3 启动长时全量 B2。若失败定位首项缺口并保留实测证据。 |

**接手顺序：** 打开同一个 `gyx-ontology` 目录（不是父目录中的 `apps/` 或 `ontology/`）→ 对照上表与[最后一条检查点](#log) → 核对 HEAD、未提交及未跟踪文件 → 重跑上一次的最小命令 → 从记录中的下一动作开始。在本页登记接续者，不靠会话、聊天摘要或某个专有插件。会话中断后若状态仍是「进行中」，先确认没有别的执行者仍在写，再接管。

## 1. 基线与分期

- **现行依据：** [12-26 客户评审稿](../../03-detailed-design/README.md)与[同目录离线原型指引](../../04-prototype/README.md)定 UX；[ADR-005](../../05-adrs/ADR-005-中台SQL实例取数.md)定两种只读渠道，[ADR-006](../../05-adrs/ADR-006-核心本体仅保留组织与员工.md)定新 Core，覆盖相关旧约束；[ITSM 真实数据设计](../../07-engineering/ITSM真实本体与数据设计.md)定业务键、表列和语义；接口变更由 [P1 接口契约](../../07-engineering/P1接口契约.md)登记。不要以旧契约中的过期示例或原型假数据作为实现依据。
- **复用而不是重建：** [旧 P1 台账](2026-12-20-p1-delivery.md)保留 P1-01～16、S0–S7 和历史证据。实际有草稿变更、身份、联合发布、样例适配器、授权运行、REST/MCP、动作确认、审计与候选入口；十二月旧通过数不等于本次验收。已定位差量：现有新发布门禁仍检查 `core_b`，样例和精确识别仍有旧单号，绑定读仍有 `mode=release` 拒绝路径，正式门户路由还是七入口（`/gov/releases`）；新版是九入口。差量编号从 P1-17 续编，不把旧任务重新标记。
- **不在本期：** 角色/数据权限专项、生产 Harness 鉴权、自动消歧、任意 SQL/SPARQL、全量实例同步建图、真实 OA 或第三个在线成员、模型评分大盘。门户不按角色分菜单或默认数据视图不等于删除既有服务端保护。外部连接仅 P1-14 解锁后按批准的范围执行；开发用合成数据及本机 Docker 独立库，不读取/复制/提交 `.env`，不发送私有代码或材料给外部服务。

| 阶段 | 任务 | 退出点 / 可并行项 |
|---|---|---|
| M0 先锁口径 | P1-17 | 锁定版本兼容、登录边界、DTO 与最小复跑基线；这是首个认领项。 |
| M1 建模与目录 | P1-18、19、20 | 主数据与新单号回归成立，目录失败不误判，九路由和检视器框架可走。19 可用已冻结的契约夹具先行；20 可独立做目录采集规则。 |
| M2 联合发布与安全读取 | P1-21、22、23、24 | 先锁路由服务再注册发布制品；只发布不切流，切流后查询才改渠。查询/映射 UI 可用冻结 DTO 做空态与点击流，但不能据此勾掉真实集成。 |
| M3 AI 与治理闭环 | P1-25、26、27 | AI 经确认入稿，评价与审计可追溯，从 A–H 走到本机回归。AI 候选引擎可在 20 完成后提前做，不必等查询 UI。 |
| 现场并行准备 | 旧 P1-14 | 只收口径和批准，不排上线日期，不用 sample 抵现场。 |

规模为**相对估算**：S 半天～1 人日，M 2～3 人日，L 4～6 人日；包含写测试、回归和交接，不含现场等待，认领时按基线调整。推荐先按一个内核执行者、一个门户执行者、按需 QA 排队；Agent 数量不折算为人日。表中「依赖」是任务关闭门槛。`migrations/` 编号、OpenAPI 契约、路由注册、`store/studio.ts` 及本台账同一时段各设一位写入者；并行前在 `CLAIM` 写清实际文件范围，共享文件冲突就串行。

<a id="tasks"></a>

## 2. 可认领任务

未勾选均未验证，以[检查点日志](#log)记录状态。每个切片执行「先记录预期 → 写断言并留 RED → 最小实现 → 留 GREEN → 复查」，不是先填完全部界面再补证据。下文「新增」是拟新增，不是当前已有测试。`K` = `apps/ontology-kernel/`，`P` = `apps/portal-web/apps/web-antd/`；`K` 的 pytest 路径均相对 K，需 PG 的命令按 B2 做。带迁移或鉴权的切片并入前做针对性安全审查。只允许以追加迁移或显式兼容策略演进，不修改已执行迁移或历史制品。

<a id="p1-17"></a>

### P1-17 · 固定基线与新旧契约（P0 / M，依赖无）

- [x] 在现工作树记录 B1 结果，再运行 B2/B3；记录通过、失败、跳过及既有改动。Docker 或端口不可用留具体障碍，不把遗漏写成通过；后续不依赖该环境的契约核对可继续。
- [x] 在 [P1 接口契约](../../07-engineering/P1接口契约.md)追加本批变更对照表：路由优先级及证据、目录快照/绑定确认、历史恢复与发布结果、分页与拒绝码、AI 任务/候选签名。每条写旧接口是否保持、请求/响应样例、错误与验证责任；变更 DDL 时同步 [元模型 DDL](../../07-engineering/元模型DDL-ontocore.md)。旧夹具分两组：历史格式、12-26 目标格式，不批量替换来消除差异。
- [x] 列出 `K/app/api/identity.py`、`K/app/runtime/authorized.py`、`P/src/router/access.ts` 现有边界：P1 菜单按本地登录展示；主体/人员编码由服务端可信会话给出，继续拒绝自报身份、不允许隐式扩大既有读取/动作范围。若旧后端权限与目标行为冲突，记录获批准的迁移方案前保持失败关闭；不把此项当成已授权改动。
- [x] **出口：** `tests/integration/test_local_identity.py`、`tests/integration/test_authorized_reads.py` 与 `tests/integration/test_mcp_transport.py` 现有基线有可复跑证据或明确环境阻塞；评审确认新旧 DTO、历史读策略、对拒绝场景的断言及里程碑。记录任何推迟决定对应的后续任务和不得开放的能力。

<a id="p1-18"></a>

### P1-18 · 主数据、ITSM 模型与完整单号（P0 / M，依赖 17）

- [x] 用 `K/tests/test_release_gates.py`、`K/tests/integration/test_release_sets.py`、`K/tests/test_projection_filters.py` 先锁三组：新 Core 仅 Organization/Employee 与 `partOf`/`worksIn` 即可过结构门；旧制品仍可按其格式只读；`GZ00000086` 命中、`GZ00000000` 不回退、`000086` 提示输入完整号，数字部分不丢前导零。旧 `INC-10086` 仅用于历史兼容回归，不作为新样例。其他单类格式按 ITSM 规格识别也不等于已开实例源。
- [x] 改 `K/app/release/{snapshot,validator}.py` 的新发布规则和隔离 fixture；给老草稿补显式升级路径和依赖检查，不直接删除稳定 ID 或重写历史。改 `K/app/adapters/sample/catalog.py`、`K/app/adapters/itsm/stub.py`、`K/app/projections/filters.py` 及相关生产调用处，用字符串业务键与状态文案。保留 `itsm:SupportGroup` 与组织不同；ITSM 其他对象按真实数据设计登记语义/映射，未批准实例源保持未配置。
- [x] **出口：** B1 相关单测 + B2 目标集成；新发布无 Core B 必选项，旧制品读/回退兼容按 17 记录且无历史覆写；样例 `GZ00000087` 缺稳定人员码停止，查询、动作和投影不各自采用不同单号口径。保留 OA 隔离回归。

<a id="p1-19"></a>

### P1-19 · 九入口与 Studio 共用定位（P1 / M，依赖 17）

- [x] 改 `P/src/router/routes/modules/studio.ts`，以[导航清单](../../07-engineering/门户全页与导航清单.md)检查四组九入口；验证 `/gov/releases`、`/settings/spaces` 兼容跳转，`/data/resolution`、`/data/metrics`、`/gov/eval` 不展示为入口。未接后的页面显示未就绪，不用示例假装有正式能力。
- [x] 在 `P/src/views/studio/{model,graph}.vue` 与 `P/src/store/studio.ts` 串通包/对象/关系定位、OA 建域与已登记入口；先保住关系画布已有改动，包/对象检视器编辑是唯一入口，跨域引用只读。退出登录清上个主体的检视、查询和待确认状态，不撤销已写草稿。清理角色菜单分支须满足 P1-17 的服务端边界。
- [x] **出口：** B3/B4；新增九路由、兼容跳转、刷新/跨页对象定位、登录/退出与域内引用的浏览器断言。复用现有 X6 图和 Vben 外壳。

<a id="p1-20"></a>

### P1-20 · 目录快照、对象绑定与漂移（P0 / L，依赖 17、18）

- [x] 新增 `K/app/model/schema_catalog.py`、`K/app/persistence/schema_catalog.py` 及下一空闲迁移；扩展 `K/app/model/binding_contracts.py`、`K/app/persistence/binding_changes.py` 和 `K/app/api/modeling.py`。由本地合成目录测试完整/不完整采集：只读定义不读业务行，不完整保留上次完整快照和既有告警，不判断删列；快照和修订可追溯。不要假设物理重命名有稳定列 ID。
- [x] 用 `tests/integration/test_bindings.py` 写失败断言：`assignment_to` 消失、`assignment_user_id` 为待人工核对候选、`short_description` 扩长、`watch_list` 新增。区分正式的风险级别、草稿发布阻断与活动 SQL 阻断；API 渠道健康读不因 SQL 目录漂移断掉。修复走 `preview → confirm → undo`，修前/后/撤销都可复检；过期 etag/快照、缺业务键或引用失败整批不写，不能强制消警。
- [x] **出口：** B2 目标集成和空库/历史库追加迁移验证；能在对象「数据来源」按稳定属性定位修复，UI 交互收口在 24。留迁移版本、失败回滚及清理范围；未接目录接口仅计 sample/integration。对应评审 B/C。

<a id="p1-21"></a>

### P1-21 · 运行路由与只读执行（P0 / L，依赖 18、20）

- [x] 拟新增 `K/app/runtime/read_routing.py`、`K/app/adapters/middle_platform/read_only.py`、`K/tests/test_read_routing.py`；在 `K/app/runtime/{authorized,registry,scope}.py` 接入。先用活动制品夹具断言「对象覆盖 > 域默认；未登记不可用；API 默认；草稿不生效；只发布不生效；失败或空结果不调另一渠」。与 22 先锁制品字段，不等待 22 的门户页面。当前连接不启用时拒绝，不伪造空数据成功。
- [x] 服务端仅以已发布表、列、业务键、承诺字段及允许的关联生成只读语句；业务值参数化，身份条件不可下推就拒绝，独立只读连接、超时及行数上限；客户端和 Harness 不传 SQL/表名/渠选择。故障以 `number` 查 `ws_order_instance` 且 `type='GZ'`，需要扩展列才按已登记 `number` 关联 `ws_incident`；不按列名推测复杂关联。禁止把中台快照用于写前核验，建单/催办始终是业务 API。
- [x] **出口（18:03 复开）：** 将无回退、上下限、缺绑定、身份拒绝及渠道/截至时间/活动集合/追踪号断言加入 `tests/integration/test_authorized_reads.py` 与 `tests/integration/test_mcp_transport.py`；本机 B2 证明同引擎同拒绝行为、审计不可用时对需留痕的请求失败关闭、无业务库写入。保留既有读写与场景回归，不算 live。对应 D 的内核部分。

<a id="p1-22"></a>

### P1-22 · 双路径发布、历史只读与恢复到草稿（P0 / L，依赖 18、20、21；门户依赖 19）

- [x] 在 `K/tests/integration/test_release_sets.py` 先锁两阶段：`validate → publish → activate`；只发布时活动指针不变，制品缺失或指针竞争时旧版保持且已冻版本可待上线；新集合原子启用 Core/ITSM 和路由。改 `K/app/api/releases.py`、`K/app/release/{compiler,service,store}.py`，复用已有端点，核对基线指针、校验报告和生产制品格式版本。回退只切运行，不覆盖草稿或复活旧确认令牌。
- [x] 改 `K/app/release/fork.py` 与 `K/app/modeling.py` 相关读/恢复路径，先核对 `mode=release` 仍拒绝的绑定/解析器读取。历史只读绑定、关系和模型从明确快照取，不借当前草稿。恢复先预览，确认时只替换联合成员并形成可撤销的新草稿操作，隔离包保持；无变化、依赖悬空或旧格式不满足已定迁移要求时显式报告，不改制品/指针。测确认并发、跨域引用、撤销及旧版本读取。
- [x] 将 `P/src/views/gov/releases.vue` 的正式页面迁至 `P/src/views/studio/releases.vue`，保留旧 URL 重定向而非双入口。左侧当前草稿/历史，右侧分项检查与差异；标明与当前上线差异、相对实际派生基线的待发布净差异。默认「发布并上线」但仍按两个阶段提交，另提供「只发布，暂不上线」。
- [x] **出口：** B2 PostgreSQL + MinIO 证明可重放、失败不切、历史/隔离依赖安全；B4 手工或自动实际点击两种发布、上线失败、回退和恢复路径。截图只能补浏览器证据，不替代制品与指针断言。对应 C/D/H 的版本部分。

<a id="p1-23"></a>

### P1-23 · 查询浏览、实例检视与局部图谱（P1 / L，依赖 19、21、22）

- [x] 新增 `P/src/views/service/query.vue`、`P/src/api/modules/query.ts`；从活动集合列对象和可用渠道（未配置可见但不可执行），不读草稿。扩展 `K/app/api/runtime.py` 已注册读口，按 P1-17 冻结的 DTO 提供完整业务键查与已登记工单列表分页；没有活动集合/不支持列表则解释，不造结果。列表排序与翻页用确定性夹具测试。
- [x] 新增 `P/src/views/service/instance-graph.vue`。从当前行按发布关系和业务键展开，1/2 跳、每关系最多 5 项、全图最多 12 节点；明确截断/缺键/缺绑定/未找到原因，不能把姓名当编码。对象、集合或会话切换时丢弃旧结果和晚到响应。通过 `GZ00000086 → 10002 → ORG-02` 与缺码 `GZ00000087` 各走一次；员工、组织也可作起点。从模型检视器带对象打开，读证据链接到审计。
- [x] **出口（18:03 复开）：** `tests/integration/test_authorized_reads.py` 验证查询与遍历边界；B3/B4 验证对象树、翻页、行检视、图谱、限额、异步切换以及拒绝状态。页面无自由 SQL 或选渠能力；对应 D/F。

<a id="p1-24"></a>

### P1-24 · 数据映射与路由工作台（P1 / M，依赖 19、20、21、22）

- [x] 新增 `P/src/views/data/mapping.vue`、`P/src/api/modules/mapping.ts`；按包/渠道筛选和搜索，对照草稿、活动集合及继承/覆盖，提供只读请求预览；总表无直接写入，包默认改动跳包检视器，对象绑定/覆盖跳对象「数据来源」。在 `P/src/views/studio/model.vue` 把映射和实例路由做成分开的预览/确认，不越过 P1-20 的校验。
- [x] 对源端变更显示两种阻断和不完整检测；调用记录按追踪号到 `P/src/views/gov/audit.vue`；连接登记仅别名、用途、范围与可证实状态，不展示地址或凭据，不引入测试连接按钮。补已绑定/未绑定/待发布/未联调态的测试。
- [x] **出口：** B3/B4 点击「预览请求 → 查看绑定 → 修改并确认 → 仅待发布 → 上线后生效」，及源端/调用记录/连接登记切换；后端 B2 重验确认与日志。对应 B/C/D/G。

<a id="p1-25"></a>

### P1-25 · AI 双来源任务与整批入稿（P1 / L，依赖 18、19、20）

- [x] 改 `K/app/{api/exchange,exchange}.py`、`P/src/views/studio/ai.vue`，保留既有 candidates/accept 兼容语义，任务存储按 17 签名设计追加迁移。测试明确两来源：中台表 / 本地文件与文本；包详情默认文本，更新默认表，无表回退文本，切换保留各自已选。换包保留材料与建模目标等文本输入、清旧表选择、作废候选；有未完成采集则拒绝生成该表的任务批次。
- [x] 用 `K/tests/integration/test_exchange.py` 锁定表/文本分开生成并保留依据，按对象归并审阅；`ws_order_instance` 完善已有对象、`sc_catalog` 新建服务目录无实例源。写前重验目标草稿 revision/etag、目录快照及来源摘要；冲突、依赖缺失或快照变化整批停止。表确认对象/属性/绑定一次落稿；文本不自动绑，候选不改运行路由或发布，通用撤销只最近一次。文件/文本只作数据，不执行脚本或 SQL，不外发输入或敏感目录。
- [x] **出口：** B2 实际事务 + B4 走 A/E/G，证明取消零写、确认可定位、旧批次不可串包、撤销后按新草稿重检。本地可注入确定性生成夹具；真实模型、敏感材料策略和费用另验。

<a id="p1-26"></a>

### P1-26 · 概览、业务验证、评价与操作审计（P1 / L，依赖 19、22、23、24、25）

- [x] 改 `K/app/api/{audit,runtime,mcp}.py`、`P/src/views/workbench/index.vue`、`P/src/views/service/verify.vue`、`P/src/views/gov/audit.vue`：显示实际待审数、未修复项、差异及运行集合；跳转保留对象/版本/追踪号。三类审计分别查业务动作、治理变更、只读证据；不记录令牌、原始上传、整行源数据或明文敏感值。目录与路由变更可由记录追到对象和版本。
- [x] 验证页只验证已上线业务域能力：先选域，再选该域已登记能力。保留本地场景的确认/幂等/未知不重发；域、能力或代次切换使待确认失效。业务验证不设 Agent 联调或评价页签。五工具入参与 Context Pack 由 MCP/实现侧测试覆盖；`execute_action` 在门户仍走预览确认。固定评价用例：精确命中、不存在不降级、两跳、缺码停，由测试和本页快捷用例覆盖，不制造准确率。样例检查不等同现场联调。
- [x] **出口：** 补 `tests/integration/{test_engineering,test_mcp_transport,test_confirmed_actions}.py` 与 B4；证明工具名称不变、REST/MCP 同引擎、确认绑定主体/动作/输入/运行代次、预览零业务写、样例确认至多写一次，回执追踪号可查且无敏感值；对应 H、概览与验证审计走查。

<a id="p1-27"></a>

### P1-27 · 隔离环境整体验收及冷接手演练（P0 出口 / M，依赖 18–26）

- [x] 用 B1–B5，按[评审 A–H](../../03-detailed-design/README.md#review)逐条记录原型与正式系统证据，区别 `prototype`、`sample`、`unit`、`integration`、`e2e`，不把复跑历史当成本轮结果。验证覆盖本批关键规则的单元/集成/浏览器路径及新增规则模块 ≥80% 的项目测试口径；覆盖工具缺失走批准的开发依赖流程，不报虚构数字。回归 OA 隔离、角色保护未降级、拒绝不换渠、版本切换与回退、确认失效。
- [x] 采用批准的合成数据复跑浏览器：至少 Chrome/Edge 分别记录，检查关键点击、键盘和主要窄宽视口；Firefox/Safari 未跑如实标原因，不写跨浏览器全覆盖。对接前跑空库和历史库升级、失败回滚及 PG/MinIO 恢复取证。
- [ ] **出口：** 由未参与当前切片的接手者只看本页，在相同工作树按「下一条命令」复现一次，留下结果和定位用时；本地门禁关闭只记「本地已验证」，现场仍需独立通过 P1-14。

<a id="p1-14"></a>

### P1-14 · 现场联调（历史 ID · 阻塞 · 不估日期）

- [ ] **业务 API 先读后写：** 接口责任方提供授权环境、允许的数据与时段、稳定处理人编码、`selfList`/关闭说明回读及催办薄 API 证据；写前核对、实际写、未知状态处置各自签认可。只有姓名时不继续跳转，不靠 SQL 补写前条件。
- [ ] **分别放行：** 中台目录接口/独立元数据账号与表列范围；实例 SQL 独立只读账号、发布对象/字段、身份下推和紧急停用责任；Harness 对接主体、场景、五工具约束和现场证据；如用真实模型，另批材料范围/评估与成本。缺任一项仅对应能力不放行，不拿隔离验证冒充授权。
- [ ] **出口：** 每个能力登记负责人、批准范围与窗口、回退和停用方案、脱敏追踪证据及现场结果，未联调的连接继续显示未联调。禁止记录凭据、真实行或私有材料原文。

<a id="checks"></a>

## 3. 本机复跑命令（Git Bash，从 `gyx-ontology` 根目录）

```bash
# B1 · 内核默认回归；未显式启用 Docker 的集成用例会跳过
(cd apps/ontology-kernel && for name in ${!ONTOCORE_@}; do unset "$name"; done && ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider)

# B2 · 本地 Docker Desktop 隔离 PG/MinIO；镜像与前提见内核 README
(cd apps/ontology-kernel && for name in ${!ONTOCORE_@}; do unset "$name"; done && ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider)

# B3 · 先确认 pnpm 11 在 PATH；本机已安装至 LOCALAPPDATA 时可在当前终端前置其 bin
# export PATH="$(cygpath -u "$LOCALAPPDATA")/ontocore-pnpm11/node_modules/.bin:$PATH"
(cd apps/portal-web && pnpm typecheck && pnpm --filter @vben/web-antd build:isolated)

# B4 · 正式门户回环入口；5177 必须空闲，内核用系统分配的回环端口，应用依赖及 Chrome 已就绪
(cd apps/ontology-kernel && for name in ${!ONTOCORE_@}; do unset "$name"; done && PLAYWRIGHT_CHANNEL=chrome ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider -s tests/integration/studio_browser.py)
# Edge 独立复跑：将 PLAYWRIGHT_CHANNEL 改为 msedge，不并行占用同一端口。

# B5 · 离线原型逻辑，本地浏览器走查另按原型 README
(cd docs/04-prototype && node --test --experimental-test-coverage tests/*.test.cjs)
```

[B2/B4 环境](../../../apps/ontology-kernel/README.md)：本机 Docker 测试夹具，仅停测试自己启动的容器/进程；端口被占用则记录阻塞。B4 给 `studio-p104.spec.ts`、`studio-f1.spec.ts` 和 `studio-c.spec.ts` 各自分配全新草稿库和制品桶；定向分别使用 `::test_studio_browser[studio]`、`::test_studio_browser[f1]` 或 `::test_studio_browser[c]`（Git Bash 下引用完整路径参数）。B5 另跑[原型 README 的 Chrome/Edge 走查](../../04-prototype/README.md#自动验证)，与正式门户严格分开。小步优先把 B1/B2 的 pytest 参数定位到具体测试文件或 `::case`；出阶段再跑相应完整命令。预期是适用用例通过，不写死旧通过数；逐条记录退出码、通过/失败/跳过、环境与重跑命令。

**A–H 冷接手定位。** 以下是可复跑的断言入口，不代表所有用例在同一工作树一次跑完。B2 先按表中节点小批验证，B4 的 `studio-p104.spec.ts` 覆盖真实页面；以最新日志区分本次通过与历史证据。

| 评审步骤 | 正式实现的定向入口（K 中相对 `tests/integration/`；浏览器用 B4） |
|---|---|
| A · 复用已有对象和属性 | `test_exchange.py::test_mixed_materials_bind_existing_incident_fields_without_changing_route` |
| B/C · 识别采集失败、修复、撤销 | `test_bindings.py::test_catalog_drift_repair_undo_and_stale_snapshot`；`test_authorized_reads.py::test_catalog_drift_after_validation_prevents_publication`；B4 独立 `studio-c.spec.ts` 验证观测与快照、修复前后校验、撤销和发布后 SQL 恢复。 |
| D · 上线切换渠道，拒绝不换渠 | `test_authorized_reads.py::test_sql_route_publish_activate_and_no_fallback` |
| E · 从物理表入稿，不开实例源 | B4「AI 建模可按物理表生成服务目录并确认入稿」；`test_exchange.py::test_catalog_table_and_text_candidates_stay_separate` |
| F/F1 · 完整号、图谱、漂移局部停止 | `test_authorized_reads.py::test_query_browse_lists_graph_and_limits` 与 `::test_employee_graph_keeps_organization_when_ticket_route_stops`；B4「查询浏览按完整单号检视并展开局部图谱」及独立 `studio-f1.spec.ts`（绑定→激活→漂移→三处审计）。 |
| G · 表和文本依据、路由只读预览 | `test_exchange.py::test_catalog_table_and_text_candidates_stay_separate`；`test_mappings.py::test_mapping_inventory_preview_and_reject_client_sql` |
| H · 业务验证、动作审计、历史恢复 | `test_confirmed_actions.py`；`test_release_sets.py::test_restore_preview_confirm_and_undo_keep_pointer`；B4「已关闭工单不能催办且拒绝可按追踪号查到」 |

<a id="checkpoints"></a>

## 4. 硬性留痕：到哪一步必须写

**先写、再做下一步。每个可独立验证的小切片或每 30 分钟至少一次，以先到为准。** 不等提交、会话结束或限流提示。预计超过 30 分钟的构建/测试在启动前记录命令、预期、环境、当前文件及复查方式；不得只剩 Agent 聊天里的进度。短检查点尽量只一条，不复制完整日志。

| 触发点 | 必写内容 | 不写不能做什么 |
|---|---|---|
| `CLAIM`：开始或换执行者 | 任务/子步、执行者、工作树/分支/HEAD、原有脏文件、预计写入范围、已验证基线或未跑、下一条命令 | 不开始改功能或与他人并写 |
| `CONTRACT`：确定或修改接口、DDL、鉴权、路由、制品、跨页行为 | 依据/契约或迁移路径，旧新兼容策略，失败行为、受影响依赖、隔离验证与回退方式；尚未批准的事项单列 | 不写公共实现或推进下游 |
| `RED`：已跑首个失败用例 | 测试路径与节点、确切命令/退出码、预期失败与实际摘要；环境失败单记 `BLOCK`，不能充当 RED | 不进入功能实现 |
| `SAVE` / `GREEN`：文件已改、子步完成、或到 30 分钟 | 已改/新增含未跟踪路径，当前行为、复跑命令与结果；未验证写 `SAVE / 未跑`，通过才写 `GREEN`；下一动作要具体且可直接运行 | 不开始下一个子步或宣称通过 |
| `BLOCK` / `PAUSE`：受阻、要交接或出现限流征兆 | 哪一步卡住、原因/解除条件/责任方、已落盘或尚未保存的内容、最短复现、下一条命令；无信号突停时用上一检查点 | 不默默切下一任务；不把环境阻塞标完成 |
| `VERIFY`：待评审或关闭任务、每阶段验收前 | 本轮实跑证据与等级、退出码、通过/失败/跳过、环境、脱敏制品路径或追踪号、未验项与回退点；核对依赖与文档 | 不勾任务、不标本地/现场已验证 |

**状态：** `待办 → 进行中 → 待评审 → 本地已验证`；可转 `暂停/阻塞`，恢复时新记 `CLAIM` 并关联前一条。现场仅 `P1-14` 按能力记通过。每次落盘先在下方追加记录、再更新顶部接手点，然后才继续；若两次写入之间中断，**最后一条该任务日志优先**。更新任务复选框前要有 `VERIFY`；把只跑 mock、跳过、构建失败写清楚，不混成通过。每条记录只写脱敏摘要，不放密码、令牌、外部数据、完整请求，截图/日志使用仓库内相对路径；不因留痕自行 Git 提交或上传。

<a id="log"></a>

## 5. 检查点日志（追加，不覆盖历史）

- **2026-12-26 · PLAN · P1-17 未认领** — `main@abe9b7f`，本地 `gyx-ontology` 工作树。当日比对九入口设计、ADR-005/006、ITSM 数据设计、发布/绑定/MCP 与浏览器测试入口；本批只写计划与入口，产品测试和现场均未执行。首个执行者先核对脏文件并写 `CLAIM`，再运行 B1；SQL、Harness、业务写及真实模型都未获本批接线授权。
- **2026-12-26 11:36 +08 · 业务验证页签收口 · CLAIM · 当前会话** — 基线：`gyx-ontology` / `main` / `abe9b7f`；原有未提交改动含内核、门户、文档与原型，本批只写 `docs/04-prototype`、对应设计文档与本台账。已做：核对业务验证三页签。决策：页面只验证已上线业务域能力，MCP 契约与固定评价留在实现侧测试，不在本页设页签。尚未保存功能改动。证据：未跑。接着做：改原型与测试。
- **2026-12-26 11:50 +08 · 业务验证页签收口 · CONTRACT · 当前会话** — 业务验证打开后先选已上线业务域，再选该域能力；隔离域不出现。去掉 Agent 联调、评价记录页签。写入仍预览确认，换域/换能力取消待确认。五工具契约与固定评价由实现侧测试和本页快捷用例覆盖。失败不换渠等既有边界不变。
- **2026-12-26 12:05 +08 · 业务验证页签收口 · VERIFY · 当前会话** — 已改 `docs/04-prototype/{index.html,verify.js,runtime-workspace.js,runtime.css,workflows.css}` 及详细设计、原型 README、阶段门禁、导航清单、门户逐页、概要设计、接入指南、需求矩阵、P1-26。证据：`docs/04-prototype` 下 `node --test tests/runtime-tools.test.cjs` 11 通过；`BROWSER_CHANNEL=msedge` 跑 `runtime-workspace.cjs`、`scenarios.cjs`、`smoke.cjs`、`overview.cjs` 均 PASS。浏览器走查：无多余页签；主数据查员工任职信息化部；运维域查处理部门到信息化部；本人报障可预览；切回主数据取消待确认。未改 `apps/`，未提交。接着做：等用户确认交互。

- **2026-12-26 11:52 +08 · 设计对齐（正式开发前） · CLAIM · 当前会话** — `gyx-ontology/main@abe9b7f`。保留当前文档和原型改动，以及 `apps/ontology-kernel/app/persistence/draft_model_changes.py` 与 `apps/portal-web/apps/web-antd/src/views/studio/graph.vue` 的原有改动。本批只写 `docs/04-prototype` 回归与原型、`docs/02-architecture`、`docs/03-detailed-design`、`docs/07-engineering` 相关规格及本台账，两份 Word 同步；不认领 P1-17 或改正式应用。上一轮 43 条原型单测和 Edge 五个走查入口通过；针对性探针证实故障单 SQL 漂移拒绝时，员工图谱仍返回该单。接着补 RED：从仓库根运行 `node --test --test-name-pattern="related reads|branch routing" docs/04-prototype/tests/runtime-tools.test.cjs`。
- **2026-12-26 11:52 +08 · 设计对齐 · CONTRACT · 当前会话** — ADR-005、006 和 12-26 详细设计仍是口径。图谱、关联检视与问询关系路径复用同一活动集合路由：每个目标读取失败只停止该分支，不出节点、不改渠，并可解释原因；正常相邻关系保留。工程规格补新增接口和兼容写法，只定义目标契约不注册路由、不改 DDL。Word 旧内容以现行 Markdown 同步；无现场接线或验收。

- **2026-12-26 11:56 +08 · 设计对齐 · RED · 当前会话** — 已保存 `docs/04-prototype/tests/runtime-tools.test.cjs` 三个用例。仓库根运行 `node --test --test-name-pattern="related reads|branch routing" docs/04-prototype/tests/runtime-tools.test.cjs`，退出 1，3 项均按预期失败：SQL 漂移工单仍在图谱及检视；任职关系未绑定时连已发布的处理人也未显示。接着共用路由判断并复跑同命令；无正式应用改动。

- **2026-12-26 12:02 +08 · 设计对齐 · SAVE · 当前会话** — `runtime-tools.js` 的图谱/检视共用读取门禁，原三个 RED 转绿，`node --test docs/04-prototype/tests/runtime-tools.test.cjs` 14 项通过。Edge `tests/runtime-workspace.cjs` 新用例退出 1：已上线 SQL 漂移，员工检视正确隐藏工单但未给阻断原因；已补模板提示待复跑。另新增 `node --test --test-name-pattern="related reads stop" docs/04-prototype/tests/runtime-tools.test.cjs`，员工精查摘要带出未单独读取的组织名（退出 1）；下一步修正摘要和业务验证逐跳查询，再全量回归。正式应用未改。

- **2026-12-26 12:18 +08 · 设计对齐 · GREEN · 当前会话** — 原型查询、图谱、检视及业务验证已共用活动取数口径。发现并单独复现 SQL 预览缺扩展表外联/故障类型过滤、关联 SQL 检视缺截至时间；已修正并回归。原型目录 `node --test --experimental-test-coverage tests/*.test.cjs` 47 通过，覆盖率行 94.30%、分支 87.11%；Edge 五个浏览器入口与 Chrome `runtime-workspace.cjs` 退出 0。Markdown 接口、概要与两份 Word 已保存；接着归档当期截图，换入最终 SQL 预览并检查链接、Word 完整性和工作树边界。

- **2026-12-26 12:27 +08 · 设计对齐（正式开发前） · VERIFY · 当前会话** — `gyx-ontology/main@abe9b7f`；本批仅写 `docs/`，原有两处 `apps/` 改动保留。已同步概要、详细、工程契约、两份 Word 与当期离线截图，补上 F1 逐跳阻断走查；详细 Word 图 9 已换成最终只读 SQL 预览。已保存，未暂存或提交。证据：在 `docs/04-prototype` 运行 `node --test --experimental-test-coverage tests/*.test.cjs`，47 项通过、退出 0，行 94.30%、分支 87.11%、函数 97.40%。用 `BROWSER_CHANNEL=msedge node tests/<入口>.cjs` 依次跑 `smoke`、`scenarios`、`schema-flow`、`runtime-workspace`、`overview`，再用 Chrome 复跑 `runtime-workspace`，均退出 0。61 份 Markdown 的本地链接与 Markdown 锚点检查无未解析项；两份 Word 压缩完整性和嵌入 SQL 图已复核。`git diff --check` 仅报既有 Markdown 行尾空白，忽略行尾空白后退出 0。样例证据：`docs/04-prototype/tests/screenshots/p1-review-{query,branch-stopped,sql,verify}-1440.png`。下一步：停在设计评审点；正式 P1-17 未认领，等用户明确开工后再按 B1 建立实现基线；无正式应用测试、客户接线或现场验收，P1-14 仍阻塞。

- **2026-12-26 12:47 +08 · 文档按原型收口 · CLAIM · 当前会话** — 基线：`gyx-ontology` / `main` / `4c7d656`；工作树干净，无未跟踪文件。用户确认概要设计内部讲解稿 Word 已删除且不再需要。本批只写 `docs/`：去掉该 Word 引用，按现行离线原型与详细设计 Markdown 收口其余残留口径；可改原型里与设计冲突的硬编码验证跳转和角色字段。不改 `apps/`，不认领 P1-17。证据：未跑。接着做：改 Markdown / 详细设计 Word / 原型待修项。

- **2026-12-26 12:52 +08 · 文档按原型收口 · SAVE · 当前会话** — 已去掉讲解稿引用，收口接入指南、画布示意、门户逐页、详细设计 Markdown/Word。原型动作页按联合成员打开对应业务域验证，隔离域不显示入口；函数表单不再展示角色。下一步：从 `docs/04-prototype` 跑单测和浏览器回归。

- **2026-12-26 12:58 +08 · 文档按原型收口 · SAVE · 当前会话** — 详细 Word 七处旧句已改写并核对 zip。补齐概要动作页、验收清单业务验证口径、契约中最近一次撤销表述。下一步：`cd docs/04-prototype`，设 `NODE_PATH` 指向 `apps/portal-web/node_modules`，用 Edge 跑 `smoke`/`scenarios`/`schema-flow`/`runtime-workspace`/`overview`。

- **2026-12-26 13:04 +08 · 文档按原型收口 · GREEN · 当前会话** — 原型单测 47 通过。Edge 五个浏览器入口均退出 0。下一步：检查 Markdown 本地链接，并用本地 HTTP 走查员工/隔离域/角色字段/故障单验证跳转。

- **2026-12-26 13:16 +08 · 文档按原型收口 · VERIFY · 当前会话** — `gyx-ontology/main@4c7d656`；本批只写 `docs/`，未改 `apps/`，未提交。已删概要讲解稿不再恢复、也不再作为现行阅读入口。详细设计 Word 已去掉旧角色/数据范围/授权表口径，封面改为详细设计与 UI 评审。原型动作页：主数据跳主数据目录，运维域跳运维问询，隔离域不显示入口；函数/动作表单、列表和变更预览不展示角色，导出 JSON 仍可带兼容字段。已保存，未暂存或提交。证据：在 `docs/04-prototype` 运行 `node --test --experimental-test-coverage tests/*.test.cjs`，47 项通过、退出 0，行 94.30%、分支 87.12%、函数 97.40%。设 `NODE_PATH` 指向 `apps/portal-web/node_modules` 后，用 `BROWSER_CHANNEL=msedge node tests/<入口>.cjs` 依次跑 `smoke`、`scenarios`、`schema-flow`、`runtime-workspace`、`overview`，均退出 0。本地 HTTP `127.0.0.1:8791` 走查：故障单跳运维问询、员工跳主数据目录、OA 请假单无验证入口、编辑函数无允许角色、变更预览 JSON 不含 `roles`。63 份现行 Markdown 本地链接检查仅剩历史参考稿中的外部 `file://` 路径。详细 Word zip 完整。8791 已停止。下一步：停在设计评审点；正式 P1-17 未认领；无正式应用测试、客户接线或现场验收，P1-14 仍阻塞。

- **2026-12-26 13:04 +08 · P1-17 · CLAIM · 当前会话** — 基线：`gyx-ontology` / `main` / `4c7d656`。原有未提交改动均为上一批评审文档/原型收口，予以保留。用户明确要求从 P1-17 做到全部差量任务，待确认问题只记录不阻塞。本任务写入范围：本台账、[P1 接口契约](../../07-engineering/P1接口契约.md)本批变更对照、必要的身份/授权边界记录；不改生产功能。证据：未跑。接着做：在 `apps/ontology-kernel` 跑 B1。

- **2026-12-26 13:06 +08 · P1-17 · GREEN · 当前会话** — B1：`apps/ontology-kernel` 下 `$env:ONTOCORE_RUN_PG_TESTS='0'; py -3.12 -m pytest -q -p no:cacheprovider`，退出 0，**101 通过 / 83 跳过**。跳过项为未启用 Docker 的集成用例。Docker Desktop 服务当前 Stopped，B2 暂不可跑。pnpm 当前 `9.4.0`，仓库要求 `>=11`。接着尝试启动 Docker Desktop 后跑 B2，并跑 B3。

- **2026-12-26 13:18 +08 · P1-17 · SAVE · 当前会话** — Docker Desktop 已拉起：`docker --context desktop-linux version` 显示 server `29.10.1`；本地已有 `postgres:16` 与 `cgr.dev/chainguard/minio:latest`。即将跑 P1-17 出口指定的三项集成基线，预期：隔离库启动后现有用例通过，不断言新 DTO。命令见接手点「下一条命令」。B3 仍待 pnpm 11。长命令先记录再跑。

- **2026-12-26 13:22 +08 · P1-17 · GREEN · 当前会话** — B2 三项基线：`apps/ontology-kernel` 下 `$env:ONTOCORE_RUN_PG_TESTS='1'; Remove-Item Env:ONTOCORE_DATABASE_URL -ErrorAction SilentlyContinue; py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_local_identity.py tests/integration/test_authorized_reads.py tests/integration/test_mcp_transport.py`，退出 0，**8 通过**。用例沿用历史 `INC-10086` 与现有角色门禁，属历史格式回归，不是 12-26 新单号验收。接着跑完整 B2、准备 pnpm 11 后跑 B3，并写契约对照。

- **2026-12-26 13:24 +08 · P1-17 · CONTRACT · 当前会话** — 已在 [P1 接口契约 §12](../../07-engineering/P1接口契约.md) 锁定路由优先级、目录/绑定、历史恢复与发布、分页拒绝码、AI 签名、身份边界和夹具分组。本批不改 DDL、不改生产代码。既有服务端角色门禁保持失败关闭。待确认五项见契约 §12.5，不阻塞后续。完整 B2 已在后台启动；B3 将用 `corepack pnpm`（11.16.0）执行，因为 PATH 上的 `pnpm` 仍是 9.4.0。

- **2026-12-26 13:26 +08 · P1-17 · BLOCK · 当前会话** — B3 首次失败：`apps/portal-web` 执行 `corepack pnpm typecheck`，退出 1，`ERR_PNPM_UNSUPPORTED_ENGINE`，嵌套脚本仍解析到 PATH `pnpm` 9.4.0。完整 B2 仍在跑，隔离 PG/MinIO 容器已起来。解除：在本会话把 pnpm 11 放到 PATH 前缀后重跑 B3，不改仓库 engines。下一条：先确认 B2，再重跑 B3。

- **2026-12-26 13:27 +08 · P1-17 · SAVE · 当前会话** — 已在本机用户目录安装 pnpm 11.16.0 前缀，当前会话 `pnpm -v` 为 11.16.0。即将重跑 B3：`apps/portal-web` 下 `pnpm typecheck; pnpm build`。完整 B2 仍无 pytest 汇总输出，继续等待。

- **2026-12-26 13:29 +08 · P1-17 · GREEN · 当前会话** — B3：会话 PATH 前缀 pnpm `11.16.0` 后，`apps/portal-web` 执行 `pnpm typecheck; pnpm build`，退出 0。`vue-tsc --noEmit` 通过，Vite 生产构建 7844 modules。系统 PATH 全局 pnpm 仍为 9.4.0，后续 B3 须继续带此前缀。完整 B2 仍在跑。

- **2026-12-26 13:38 +08 · P1-17 · VERIFY · 当前会话** — 本轮证据：B1 `101 passed, 83 skipped` 退出 0；三项集成基线 `8 passed` 退出 0；完整 B2 `184 passed, 1 warning` 退出 0；B3 typecheck+build 退出 0。契约 §12 已写，DDL 本批未改。身份边界保持失败关闭。本批未改 `apps/`。未提交。评审确认项按用户「记录不阻塞」记入契约 §12.5，对应后续：角色迁移方案未批前不放宽服务端保护；查询/映射新 DTO 由 P1-20～25 落地；现场能力继续不开放。P1-17 标待评审，按依赖进入 P1-18。下一条：核对工作树后写 P1-18 `CLAIM`。

- **2026-12-26 13:40 +08 · P1-18 · CLAIM · 当前会话** — 基线 `main@4c7d656`。保留全部未提交 docs。写入范围：内核发布门禁/样例/单号过滤及相关测试；种子补 `partOf`；不改门户、不接现场、不改已执行迁移。预期先 RED：仅 Organization/Employee + partOf/worksIn 仍被旧 `core_b` 挡住；`GZ00000086` 尚未成为新样例。下一条：补断言后跑 P1-18 相关单测。

- **2026-12-26 13:43 +08 · P1-18 · RED · 当前会话** — `apps/ontology-kernel`：`py -3.12 -m pytest -q -p no:cacheprovider tests/test_p118_master_data_and_tickets.py`，退出 1，**6 失败**。失败点：`core_b` 仍为必检；`classify_ticket_query` 缺失；样例仍无 `GZ00000086`。下一条：改门禁、单号分类与样例后复跑该文件。

- **2026-12-26 13:52 +08 · P1-18 · GREEN · 当前会话** — 已改发布门禁（`core_b` 改为不适用）、`partOf` 种子、GZ 样例/桩/过滤。B1：`$env:ONTOCORE_RUN_PG_TESTS='0'; py -3.12 -m pytest -q -p no:cacheprovider`，退出 0，**107 通过 / 83 跳过**。下一条：B2 跑发布、授权读、MCP、草稿模型、确认动作。

- **2026-12-26 13:58 +08 · P1-18 · RED · 当前会话** — 目标 B2 退出 1：**3 失败 / 26 通过**。失败：校验响应不含 `required` 字段；Core 关系计数因 `partOf` 变为 2。授权读/MCP/动作已通过。下一条：修正这三处断言后复跑失败用例。

- **2026-12-26 14:01 +08 · P1-18 · GREEN · 当前会话** — 三处失败用例复跑退出 0，**3 通过**。下一条：复跑 P1-18 目标 B2 全集。

- **2026-12-26 14:05 +08 · P1-18 · VERIFY · 当前会话** — B1 `107 passed, 83 skipped` 退出 0。目标 B2 `31 passed` 退出 0（发布/授权读/MCP/草稿/动作/OA/投影）。新样例 `GZ00000086→10002→ORG-02`，`GZ00000087` 缺码停止，`000086` 提示完整单号。历史 `INC-10086` 仍识别为兼容精确号，但不再作为新样例。旧草稿若仍含 Customer 等类型只提示保留、不删稳定 ID。未批准实例源：`ServiceRequest` 等未写入样例目录。待确认：ITSM 其余对象是否本批写入测试种子，还是放到 P1-20 目录映射。未提交。下一条：认领 P1-19。

- **2026-12-26 14:08 +08 · P1-19 · CLAIM · 当前会话** — 基线 `main@4c7d656`。写入范围：门户路由、占位/版本页、Studio store 定位、`studio-p104.spec.ts`。不改内核角色门禁，不接现场。下一条：改九入口并加浏览器断言。

- **2026-12-26 14:16 +08 · P1-19 · GREEN · 当前会话** — 已加四组九入口、兼容跳转、查询/映射未就绪页、跨页定位与退出清理。B3：pnpm 11.16.0 `typecheck && build` 退出 0。8787/5177 空闲。下一条：B4 `tests/integration/studio_browser.py`。

- **2026-12-26 14:22 +08 · P1-19 · RED · 当前会话** — B4 退出 1，Playwright **6 失败**。原因：侧栏手风琴只展开当前组，原子菜单定位点不到「本体模型」。已改测试先展开分组。下一条：复跑 B4。

- **2026-12-26 13:53 +08 · P1-19 · RED · 当前会话** — 基线 `main@4c7d656`。B4 复跑退出 1：Playwright **5 失败 / 1 通过**（拖动用例通过）。失败摘要：`预览属性`、Incident 标题、跨包只读提示各命中 2 个节点；九入口用例点「工作台」同时命中菜单与面包屑。页面快照显示两个「本体模型」标签且主区渲了两份检视器。原因：`router.replace` 写入定位 query 后，标签 key 默认用 `fullPath`。下一条：路由设 `fullPathKey: false`，e2e 改为菜单内点击，再复跑 B4。证据：`apps/portal-web/apps/web-antd/test-results/`。

- **2026-12-26 13:56 +08 · P1-19 · SAVE · 当前会话** — 已改 `studio.ts`、`model.vue`、`graph.vue`、`studio-p104.spec.ts`。定位 query 不再拆出第二份「本体模型」标签。B3/B4 尚未复跑。下一条：PATH 使用 pnpm 11 跑 B3，再跑 B4。

- **2026-12-26 13:58 +08 · P1-19 · GREEN · 当前会话** — B3：`apps/portal-web` 下 pnpm 11.16.0 `typecheck && build` 退出 0，7848 modules。即将复跑 B4，预期 6 条浏览器用例通过。长命令先记录再跑。

- **2026-12-26 13:57 +08 · P1-19 · RED · 当前会话** — B4 退出 1，Playwright **4 通过 / 2 失败**。九入口：跳转 `/studio/releases` 后 `版本管理` 同时出现在菜单、面包屑、标签和页标题。退出：头像是 `img`「隔离测试」，文本定位点不到。下一条：改 e2e 后复跑 B4。

- **2026-12-26 13:59 +08 · P1-19 · SAVE · 当前会话** — e2e 改为在主内容区断言「版本管理」，退出点击头像 `img`。即将复跑 B4。

- **2026-12-26 14:00 +08 · P1-19 · RED · 当前会话** — B4 退出 1，Playwright **5 通过 / 1 失败**。九入口与跨页定位已过。退出失败：默认偏好把退出按钮放在顶栏，点击后先出「是否退出登录？」确认框，下拉里没有「退出登录」文案。下一条：e2e 用 Alt+Q 打开确认框并确认，再复跑 B4。

- **2026-12-26 14:02 +08 · P1-19 · VERIFY · 当前会话** — B3：pnpm 11.16.0 typecheck+build 退出 0。B4：`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider -s tests/integration/studio_browser.py` 退出 0，Playwright 6 passed。九入口、旧地址跳转、查询/映射未就绪、跨页 Incident 定位与刷新、跨包只读、退出后清空检视均有浏览器断言。定位 query 使用 `fullPathKey: false`，避免拆出第二份页面。未提交。待确认：OA 建域沿用模型页已有表单，本批未另加浏览器用例。下一条：认领 P1-20。

- **2026-12-26 14:05 +08 · P1-20 · CLAIM · 当前会话** — 基线 `main@4c7d656`。保留 P1-18/19 与 docs。写入范围：迁移 011、目录采集/快照、绑定确认重验、漂移检测、`test_bindings.py`、DDL 与契约登记。不接现场目录，只用本地合成表列定义，不读业务行。下一条：写 RED 断言。

- **2026-12-26 14:06 +08 · P1-20 · CONTRACT · 当前会话** — 追加迁移 `011_schema_catalog.sql`：不可变 `catalog_snapshot/table/column` 与包级完整快照指针。`GET /metadata/tables` 只回表列定义。合成采集 `POST /metadata/collect` 仅 sample。完整快照才替换指针；不完整/失败保留上次完整快照和既有告警，不报删列。列 ID 按快照+表+列名生成，不假设物理重命名稳定。绑定增加 `tableId/snapshotId/columnId`，确认前重验当前完整快照与 etag。漂移：缺列阻断发布与 SQL 读；扩长/新增列提醒；API 渠不因 SQL 目录漂移中断。修复走 preview/confirm/undo，无强制消警口。回退：不改已执行迁移。待确认：其余 ITSM 对象本批是否写入样例目录——先登记 `ws_order_instance`/`ws_incident`/`sc_catalog` 表定义，实例源仍按未批准保持未配置。

- **2026-12-26 14:10 +08 · P1-20 · RED · 当前会话** — 集成：`test_bindings.py` 两条目录用例失败，`POST /metadata/collect` 返回 404。单元：`tests/test_schema_catalog.py` 因模块未建在收集阶段失败，不单记为断言 RED。下一条：实现迁移、采集、绑定与漂移。

- **2026-12-26 14:28 +08 · P1-20 · SAVE · 当前会话** — 已加 `011_schema_catalog.sql`、合成目录、采集/漂移 API、`put_data_binding` 与发布 `schema_reference` 阻断。目标用例 `10 passed`。即将跑 B1 与目标 B2。长命令先记录再跑。

- **2026-12-26 14:20 +08 · P1-20 · VERIFY · 当前会话** — B1：`ONTOCORE_RUN_PG_TESTS=0 pytest` 退出 0，`110 passed, 85 skipped`。目标 B2：`test_draft_model.py test_bindings.py test_release_sets.py test_oa_reuse.py` 退出 0，`31 passed`。另一次未关 PG 开关的全量 pytest 退出 0，`195 passed`，记为额外集成证据而非 B1。迁移 011 可在历史库追加并重复执行。对象数据来源 UI 留到 P1-24。未接中台目录。待确认：其余 ITSM 对象实例源仍未配置。未提交。下一条：认领 P1-21。

- **2026-12-26 14:21 +08 · P1-21 · CLAIM · 当前会话** — 认领运行路由与只读执行。写入范围：`read_routing.py`、中台只读样例、路由草稿/发布与运行时授权读，以及对应测试和台账。不覆盖 docs/原型未提交改动，不读 `.env`。

- **2026-12-26 14:24 +08 · P1-21 · CONTRACT · 当前会话** — 迁移 `012_query_routes.sql` 增加 `query_route` 元素与 `query_route_def`；草稿变更 `put_query_route`。制品 `registry.queryRoutes` / `dataBindings` 随发布冻结。运行时只读活动集合：对象覆盖 > 域默认 > API。SQL 用参数化样例语句查 `ws_order_instance.number` 且 `type='GZ'`，需要扩展列才按 `number` 关联 `ws_incident`。未联调 `503 adapter_not_ready`，源失败 `502 adapter_error`，缺绑定 `409 missing_key`，身份不能下推 `403`。失败/空结果不换渠。客户端传 SQL/表名/渠选择拒绝。现场 SQL 仍未联调。回退：不切活动集合则旧 API 读保持。

- **2026-12-26 14:25 +08 · P1-21 · RED · 当前会话** — `pytest -q tests/test_read_routing.py` 退出 2，收集失败 `ModuleNotFoundError: app.runtime.read_routing`。下一条：补集成断言并实现路由与只读适配器。

- **2026-12-26 14:36 +08 · P1-21 · GREEN · 当前会话** — 单元 `tests/test_read_routing.py` 退出 0，`4 passed`。已加迁移 012、`query_route` 草稿变更、制品冻结、授权读渠道路由和样例 SQL。即将跑目标 B2。长命令先记录再跑。

- **2026-12-26 14:43 +08 · P1-21 · VERIFY · 当前会话** — 目标 B2：`test_authorized_reads.py test_mcp_transport.py test_release_sets.py` 退出 0，`12 passed`。B1：`ONTOCORE_RUN_PG_TESTS=0 pytest` 退出 0，`114 passed, 86 skipped`。默认 API 读带 `channel=api`；SQL 覆盖发布后才改渠；只发布不切流；SQL 关闭返回 `503 adapter_not_ready` 且不回退 API。样例 SQL 不写业务库。待确认：现场只读 SQL 账号与身份下推仍属 P1-14。未提交。下一条：认领 P1-22。

- **2026-12-26 14:45 +08 · P1-22 · CLAIM · 当前会话** — 认领双路径发布、历史只读与恢复。写入范围：`modeling.py` 发布读、`releases.py` 恢复、`studio/releases.vue`、对应测试与台账。保留未提交文档/原型。不覆盖他人改动。

- **2026-12-26 14:48 +08 · P1-22 · RED · 当前会话** — `pytest tests/integration/test_release_sets.py::test_release_mode_reads_published_snapshot_not_later_draft ::test_restore_preview_confirm_and_undo_keep_pointer` 退出 1。前者 `mode=release` 仍 404「发布快照尚未提供」；后者 restore-preview 404。下一条：实现历史快照读与联合恢复。

- **2026-12-26 15:05 +08 · P1-22 · GREEN · 当前会话** — `test_release_sets.py test_oa_reuse.py` 退出 0，`11 passed`。B3 typecheck+build 退出 0。B1 `114 passed, 88 skipped`。门户已迁到 `studio/releases.vue`，提供发布并上线 / 只发布暂不上线。即将跑 B4。待确认：恢复确认暂走专用 `/restore-confirm`，未复用单稿 `/changes/{id}/confirm`。

- **2026-12-26 15:08 +08 · P1-22 · VERIFY · 当前会话** — B2 目标 `11 passed`。B3 退出 0，7850 modules。B4 `studio_browser.py` 退出 0，Playwright `6 passed`。`mode=release` 读发布快照；恢复确认/撤销不改指针。B4 已看到两种发布按钮，未在本轮自动点完整发布失败回退链。待确认：恢复确认未走通用 `/changes/{id}/confirm`。未提交。下一条：认领 P1-23。

- **2026-12-26 15:10 +08 · P1-23 · CLAIM · 当前会话** — 认领查询浏览、实例检视与局部图谱。写入范围：`runtime.py`/`authorized.py`、`query.vue`/`instance-graph.vue`、对应测试与台账。

- **2026-12-26 15:12 +08 · P1-23 · RED · 当前会话** — `test_query_browse_lists_graph_and_limits` 退出 1，`GET /runtime/object-types` 404。下一条：注册对象目录、列表和局部图谱读口。

- **2026-12-26 14:42 +08 · P1-23 · GREEN · 当前会话** — 基线 `main@4c7d656`。已注册 `GET /runtime/object-types`、`POST /runtime/instance-lists`、`POST /runtime/instance-graph`；Employee/Organization 按真实包键解析路由。已写门户 `query.vue` / `instance-graph.vue` / `query.ts`，e2e 不再期望查询页未就绪。证据：`$env:ONTOCORE_RUN_PG_TESTS='1'; py -3.12 -m pytest -q tests/integration/test_authorized_reads.py::test_query_browse_lists_graph_and_limits tests/integration/test_authorized_reads.py::test_scope_path_evidence_and_denied_subjects -p no:cacheprovider` 退出 0，`2 passed`。待确认：建模工程师仍受场景角色门槛限制；B4 隔离账号是否附加 `itsm_ops` 只用于点击流。接着做：补查询页分组/翻页/检视跳转与 B3/B4。

- **2026-12-26 14:50 +08 · P1-23 · SAVE · 当前会话** — 已补查询页分组、翻页、审计跳转和模型检视器「在查询浏览中打开」；列表游标绑定 `releaseSetId`。B4 隔离夹具将发布并激活样例集合，账号附加 `itsm_ops` 仅用于点击流，不改生产授权。即将跑：`$env:ONTOCORE_RUN_PG_TESTS='1'; py -3.12 -m pytest -q tests/integration/test_authorized_reads.py::test_query_browse_lists_graph_and_limits -p no:cacheprovider`；然后 B3 `pnpm typecheck && pnpm build`；B4 `studio_browser.py`。

- **2026-12-26 14:54 +08 · P1-23 · GREEN · 当前会话** — 列表游标复测退出 0，`1 passed`。B3 typecheck+build 退出 0，7853 modules。即将跑 B4。

- **2026-12-26 14:46 +08 · P1-23 · RED · 当前会话** — B4 `studio_browser.py` 退出 1，Playwright `6 passed, 1 failed`。失败点是查询页定位 `/故障|Incident/` 同时命中对象按钮和「列出故障单」。已改为精确按钮名 `Incident · api`。下一条：重跑 B4。

- **2026-12-26 14:52 +08 · P1-23 · VERIFY · 当前会话** — B2 目标 `test_query_browse_lists_graph_and_limits` 退出 0。B3 typecheck+build 退出 0，7853 modules。B4 `studio_browser.py` 退出 0，Playwright `7 passed`：完整单号 `GZ00000086` 两跳到 `10002`/`ORG-02`，`GZ00000087` 停在 `missing_key`，`000086` 提示完整单号，模型检视器可带对象打开查询浏览。待确认：B4 隔离账号附加 `itsm_ops` 仅用于点击流；建模工程师仍受场景角色门槛。恢复确认仍走专用端点。未提交。下一条：认领 P1-24。

- **2026-12-26 14:53 +08 · P1-24 · CLAIM · 当前会话** — 认领数据映射与路由工作台。写入范围：`/data-mappings*` 读口与预览、`mapping.vue`、对象「数据来源」、对应测试与台账。总表只读，维护回对象或包草稿预览/确认。不接现场，不展示连接地址或凭据。下一条：补 `GET /data-mappings` RED。

- **2026-12-26 14:54 +08 · P1-24 · RED · 当前会话** — `tests/integration/test_mappings.py::test_mapping_inventory_preview_and_reject_client_sql` 退出 1，`GET /data-mappings` 404。下一条：实现映射总表、连接登记和只读请求预览。

- **2026-12-26 14:58 +08 · P1-24 · CONTRACT · 当前会话** — 新增只读 `GET /data-mappings`、`GET /data-mappings/connections`、`POST /data-mappings/request-preview`。预览拒绝客户端 SQL/表名/渠选择；连接登记只返回别名、用途、范围和未联调状态。维护仍走既有 preview/confirm。旧漂移读口保持。

- **2026-12-26 14:59 +08 · P1-24 · GREEN · 当前会话** — `test_mapping_inventory_preview_and_reject_client_sql` 退出 0，`1 passed`。草稿 SQL 覆盖后 `pendingPublish` 为真，预览语句含 `%(ticket)s`。接着做：门户工作台与对象数据来源。

- **2026-12-26 15:08 +08 · P1-24 · GREEN · 当前会话** — `test_mappings.py test_bindings.py` 退出 0，`8 passed`。B3 typecheck+build 退出 0，7854 modules。即将跑 B4。

- **2026-12-26 15:02 +08 · P1-24 · VERIFY · 当前会话** — B2 `test_mappings.py test_bindings.py` 退出 0，`8 passed`。B3 退出 0，7854 modules。B4 Playwright `8 passed`：映射页可预览 Incident 请求、跳到对象数据来源，并切换源端变更/调用记录/连接登记。内核确认 SQL 覆盖后标待发布。B4 未自动点完整「修改并确认 → 上线后生效」链。待确认：对象数据来源本批先做路由预览，列绑定编辑仍走既有接口。未提交。下一条：认领 P1-25。

- **2026-12-26 15:04 +08 · P1-25 · CLAIM · 当前会话** — 认领 AI 双来源任务与整批入稿。写入范围：迁移 014、`exchange.py`、AI 页、`test_exchange.py`。保留旧 `source` 文本兼容。表生成用本地确定性夹具，不外发材料。下一条：补目录表候选 RED。

- **2026-12-26 15:06 +08 · P1-25 · RED · 当前会话** — `test_catalog_table_and_text_candidates_stay_separate` 退出 1，`source` 与 `sources` 混传仍返回 200。下一条：实现双来源生成、快照重验和整批预览。

- **2026-12-26 15:12 +08 · P1-25 · CONTRACT · 当前会话** — `source` 与 `sources[]` 互斥。目录表任务重验完整快照，未完成采集返回 `409 catalog_stale`。表候选可带 `bindingPlan`，文本不自动绑、不改路由。采纳只出预览，确认在同一事务写入对象/属性/绑定。迁移 014 为批次追加 `signature`。下一条：改内核与 AI 页后重跑 `test_exchange.py`。

- **2026-12-26 15:18 +08 · P1-25 · GREEN · 当前会话** — `apps/ontology-kernel`：`$env:ONTOCORE_RUN_PG_TESTS='1'; py -3.12 -m pytest -q tests/integration/test_exchange.py -p no:cacheprovider` 退出 0，`3 passed`。目录表可生成 Incident 完善候选和 ServiceCatalog；确认后对象入稿。未完成采集后生成与旧批次采纳均 409。待确认：表采纳在采集未完成时按契约重验快照，测试改为先确认再做未完成采集。下一条：B2 回归、B3 与 AI 浏览器走查。

- **2026-12-26 15:32 +08 · P1-25 · GREEN · 当前会话** — B2 `$env:ONTOCORE_RUN_PG_TESTS='1'; py -3.12 -m pytest -q tests/integration -p no:cacheprovider --ignore=tests/integration/studio_browser.py` 退出 0，`92 passed`。下一条：PATH 前置 pnpm 11 后跑 B3，再跑 B4。

- **2026-12-26 15:34 +08 · P1-25 · GREEN · 当前会话** — B3 PATH 前置 `%LOCALAPPDATA%\ontocore-pnpm11` 后 `pnpm typecheck && pnpm build` 退出 0，7854 modules。下一条：B4 `tests/integration/studio_browser.py`。

- **2026-12-26 15:38 +08 · P1-25 · RED · 当前会话** — B4 退出 1，AI 用例按 `ServiceCatalog` 断言，页面候选显示「服务目录」。候选已生成。下一条：改断言后重跑 B4。

- **2026-12-26 15:42 +08 · P1-25 · VERIFY · 当前会话** — B1 `$env:ONTOCORE_RUN_PG_TESTS='0'; py -3.12 -m pytest -q -p no:cacheprovider` 退出 0，`114 passed / 91 skipped`。B2 集成 `92 passed`。B3 退出 0。B4 Playwright `9 passed`：AI 页采集样例目录、选 `sc_catalog`、生成服务目录候选并确认后，本体模型可见 ServiceCatalog。待确认：B4 未单独演示取消预览零写和整批撤销；内核测试已覆盖预览不改 etag。未提交。下一条：认领 P1-26。

- **2026-12-26 15:44 +08 · P1-26 · CLAIM · 当前会话** — 认领概览、业务验证与操作审计。写入范围：`audit.py`、概览/验证/审计页、`test_engineering.py`、B4。验证页改用 GZ 样例，动作仍预览确认。下一条：补工作台、审计关键字和场景目录 RED。

- **2026-12-26 15:46 +08 · P1-26 · RED · 当前会话** — `test_workbench_audit_and_trace_lookup` 退出 1，摘要缺少 `releaseHref`。下一条：补工作台漂移计数、审计关键字和目录场景列表，并改三页。

- **2026-12-26 16:02 +08 · P1-26 · GREEN · 当前会话** — `$env:ONTOCORE_RUN_PG_TESTS='1'; py -3.12 -m pytest -q tests/integration/test_engineering.py tests/integration/test_mcp_transport.py -p no:cacheprovider` 退出 0，`4 passed`。工作台返回上线入口与漂移计数，审计支持关键字，目录列出可见场景。确认动作与 OA 隔离 `6 passed`。B3 退出 0。下一条：B4。

- **2026-12-26 16:08 +08 · P1-26 · RED · 当前会话** — B4 退出 1。概览与 GZ 快捷用例已走过，审计页 `关键字` 占位与残留页冲突。下一条：改成「审计关键字」后重跑 B4。

- **2026-12-26 16:16 +08 · P1-26 · VERIFY · 当前会话** — B4 Playwright `10 passed`：概览可见上线集合，业务验证按 GZ00000086 精确命中、GZ00000000 不降级、两跳到 10002、GZ00000087 `missing_key`，并可跳到审计。`test_confirmed_actions.py` 与 `test_oa_reuse.py` 退出 0。待确认：B4 未点本人报障/催办预览确认链，动作零写由内核测试覆盖。未提交。下一条：认领 P1-27。

- **2026-12-26 16:18 +08 · P1-27 · CLAIM · 当前会话** — 认领隔离环境整体验收。本执行者可复跑 B1–B5 和 A–H 证据；冷接手须另一人。`pytest-cov` 未安装，不报虚构覆盖率。下一条：B2 全量、B3，以及原型 Chrome/Edge 走查。

- **2026-12-26 16:24 +08 · P1-27 · GREEN · 当前会话** — B1 `114 passed / 91 skipped`。B3 退出 0，7854 modules。B5 单元 `47 passed`，原型模块行覆盖 `94.30%`。原型 Chrome 与 Edge 走查均 PASS：smoke/scenarios/schema-flow/runtime-workspace/overview。Firefox/Safari 未跑。B2 仍在跑。

- **2026-12-26 16:42 +08 · P1-27 · GREEN · 当前会话** — B2 集成 `92 passed`。B4 Chrome Playwright `10 passed`。空库由隔离 Docker 每次从 001 追加到 014。PG dump/restore 保留审计行。MinIO 由 B2/B4 夹具启动。下一条：正式门户 Edge 复跑 B4。

- **2026-12-26 16:48 +08 · P1-27 · VERIFY · 当前会话** — 本轮证据，非正式冷接手。B1 `114 passed / 91 skipped`。B2 `92 passed`。B3 退出 0。B4 Chrome 与 Edge 各 `10 passed`。B5 单元 `47 passed`；原型 Chrome/Edge 走查 PASS。Firefox/Safari 未跑，原因是本机验收只要求 Chrome/Edge。内核 `pytest-cov` 未安装，未报生产覆盖率。A–H：A 内核表候选完善 Incident，B4 未单独取消预览；B 原型走查 + `test_bindings` 采集失败保留快照；C `test_catalog_drift_repair_undo_and_stale_snapshot`；D `test_sql_route_publish_activate_and_no_fallback`；E B4 确认 ServiceCatalog；F B4 查询/验证 GZ 样例；F1 原型 runtime-workspace，正式门户未单独点 S2 漂移分支；G 映射 B4 + AI 双来源内核测试，混合表/文本未做正式门户点击；H B4 业务验证 + `test_restore_preview_confirm_and_undo_keep_pointer`。OA 隔离 `test_oa_reuse` 通过。待确认项仍开放：login/`me` 保留 `roles`、恢复确认专用端点、B4 隔离用户兼 `itsm_ops`、P1-24 未自动点完整上线链、P1-26 未点报障/催办确认。未提交。本地已验证。冷接手须另一执行者。现场仍阻塞于 P1-14。下一条：另一执行者只看本页，按 B1 起复跑。

- **2026-12-26 17:53 +08 · P1-27 冷接手 · CLAIM · 本轮执行者** — 从本台账定位到 B1–B5；17:53 已核对同一 `gyx-ontology/main@4c7d656`，工作树有 92 条状态项（含未跟踪的实现、迁移、测试和文档），全部保留。首个写入范围仅本台账；不改分支、不提交、不接现场。下步执行 [B1](#checks)，量测到首个复跑用时；再检查本机 Docker、pnpm 11 和 B4 独立入口，依据红绿结果及 A–H 未走全的路径单独登记补测。

- **2026-12-26 17:54 +08 · P1-27 冷接手 · SAVE · 本轮执行者** — 从接手点定位并在约 90 秒内复现 B1：移除继承的 `ONTOCORE_*` 后设置 `ONTOCORE_RUN_PG_TESTS=0`，`114 passed / 91 skipped`，退出 0；Starlette TestClient 有 1 条弃用提示。Docker `desktop-linux` 是本机管道、Engine `29.10.1`、PG16/MinIO 镜像已在本机。B3/B4 的 Vben 启动默认会加载门户环境文件，按边界暂不原样启动；未打开这些文件。先并行执行 B2 和 B5，B3 的 typecheck 可独立验证；随后给 B3 构建和 B4 配置不读 `.env` 的隔离入口，再补正式门户 A–H 缺口。内核 `coverage` / `pytest-cov` 未安装。

- **2026-12-26 17:58 +08 · P1-27 隔离门户复跑 · CONTRACT · 本轮执行者** — B3 类型检查用 `%LOCALAPPDATA%/ontocore-pnpm11/node_modules/.bin` 前置 PATH，pnpm `11.16.0`，退出 0。B5 47 通过，行 94.30%、分支 87.12%。为不让 B3/B4 打开门户现有 `.env*`，添加显式本机验证构建/开发入口：Vite 禁止读取环境文件，Vben 的辅助加载器从经过文件名检查的隔离工作目录解析，使用固定 hash 路由和现有回环代理；浏览器夹具仅在隔离模式使用此入口。业务页面、凭据、生产构建及普通启动不改。写入范围：门户本地验证脚本、`@vben/web-antd` 脚本配置、Playwright 配置和本台账。接着做：先从现有脚本合同确认隔离入口未接入，再实现并运行 B3/B4；内核运行边界的只读安全复核独立进行，无并行写入。

- **2026-12-26 17:58 +08 · P1-27 隔离门户复跑 · RED · 本轮执行者** — 在 `apps/portal-web` 用 Node 读取 `apps/web-antd/package.json` 和 `playwright.config.ts`（不读取 dotenv），断言 `build:isolated` / `dev:isolated` 与夹具命令已连接。退出 1：第一个断言失败，隔离构建未登记。下一条：实现后重新检查连接，并用隔离入口实际构建和运行 B4。

- **2026-12-26 18:02 +08 · P1-27 隔离门户复跑 · RED · 本轮执行者** — 脚本合同已接线，实际 B3 隔离构建退出 1：Vben 配置中的 `pkg-types` 无法从 `node_modules` 定位包清单。普通构建未执行，环境文件仍不读。定位 Vben cwd 根路径后再复跑。B2 全量仍独立运行。

- **2026-12-26 18:03 +08 · P1-21/23 · CLAIM/CONTRACT · 本轮执行者** — 正式运行时复核发现：SQL 目前只看发布绑定是否存在，不复核最新目录观察；图谱分支、路径及列表没有统一采用当前集合的对象/函数许可。重新开启这些验收项；不扩大既有身份范围。先验证已经冻结的 SQL 绑定在重新采集同结构时仍可读，已绑定列改名或采集不完整时 SQL 调用前停止，API 不受影响；只改本机样例和内核契约，不接现场。后续继续校验已发布关系和每跳目标。先写 `tests/integration/test_authorized_reads.py` 的真实目录/发布生命周期回归，按 B2 运行目标用例。

- **2026-12-26 18:09 +08 · P1-21 · RED · 本轮执行者** — `pytest -q tests/integration/test_authorized_reads.py -k active_sql_catalog -p no:cacheprovider`：本机 PostgreSQL/MinIO，2 条都在预定断言失败（新同构快照 SQL 读取正常，漂移/不完整观察时仍错误返回 200，预期 `409 catalog_stale`）。下一条：在内核取数前比对活动制品绑定的列和最新目录，修复后复跑。

- **2026-12-26 18:09 +08 · P1-27 B3 · SAVE/GREEN · 本轮执行者** — 使用包清单所在且无 dotenv 条目的 `internal/vite-config` 作为 Vben 工作目录，真实应用根仍指向 `apps/web-antd`，显式选用 application 配置。`pnpm --filter @vben/web-antd build:isolated` 退出 0，7854 模块、30.22 秒；输出在依赖目录的独立缓存下。仍有 Vite 弃用/缓存路径警告，不冒称普通生产版已复验。下一条：使用隔离 `studio_browser.py` 启动正式门户复跑 B4。

- **2026-12-26 18:13 +08 · P1-27 B4 · BLOCK · 本轮执行者** — 隔离 Chrome 启动命令在执行前被本次会话的自动权限分类器拦截（`PII Data Handling`）。夹具原计划仅用本机临时 PG/MinIO、合成账号及回环服务。未启动浏览器或服务，不换工具绕过；浏览器证据仍待复跑。内核独立测试继续。

- **2026-12-26 18:13 +08 · P1-23 F1 · CONTRACT · 本轮执行者** — 新增员工起点的正式一跳验收：场景显式声明正向 `worksIn` 与反向 `assignedTo`，登记工单只读按处理人过滤能力；S1 时组织 API 与故障单 SQL 同时可读，S2 只保留组织分支，停止信息不含目标数据。执行 `pytest -q tests/integration/test_authorized_reads.py -k employee_graph_keeps -p no:cacheprovider`（B2 同一套本机隔离要求）。

- **2026-12-26 18:16 +08 · P1-27 B2 · VERIFY · 本轮执行者** — 开发前启动的全量内核回归退出 0：`205 passed, 1 warning`，耗时 18:56。只证明修改前基线，不包括新列漂移或新图谱用例；新目标回归独立运行。

- **2026-12-26 18:17 +08 · P1-23 F1 · RED · 本轮执行者** — 员工图谱目标用例退出 1：S1 读到员工与组织 API 节点，但预期的工单 SQL 节点缺失，证实反向分支未实现。另 `tests/test_schema_catalog.py` 3 通过、1 预期失败（类型或可空性改变被误标为普通扩长）。下一步以冻结关系键、显式路径、已发布只读过滤与目标逐跳取数实现；不从运行时扫描业务表。

- **2026-12-26 18:24 +08 · P1-21/23 · SAVE · 本轮执行者** — 最新目录观察检查拒绝不完整和已上线物理列不兼容，比较活动制品而非草稿；相同新快照仍可读。首次复跑的 SQL 断言通过，2 个追加的 API 对照因测试误用请求字段 `employeeCode` 触发既有禁止自报主体字段校验，修正对照为业务键 `id`；当时另 4 个目标测试通过。已写入冻结键、路由逐跳解析、声明的反向过滤、节点字段裁剪及失败分支不吐目标字段；全部待 B2 验证，不将实现记为通过。开始跑 `tests/test_schema_catalog.py tests/test_read_routing.py tests/integration/test_authorized_reads.py tests/integration/test_mcp_transport.py`。B3 隔离接线后的 `pnpm typecheck` 再次退出 0。

- **2026-12-26 18:24 +08 · P1-23 · CONTRACT · 本轮执行者** — 正常 REST/MCP 精确读与已公布的属性范围应一致；为已发布仅主键的合成场景，添加两入口只回主键的同契约测试。执行 `pytest -q tests/integration/test_mcp_transport.py -k readonly_calls -p no:cacheprovider` 先留 RED。证据回读继续按当前主体和场景裁剪，不把内部行过滤字段作为公开数据。

- **2026-12-26 18:28 +08 · P1-23 · RED · 本轮执行者** — MCP 目标用例退出 1：正常精确读发布范围仅 `ticketNo`，仍额外返回 8 个合成适配器字段；在预定等值断言失败。下一条：REST/MCP 共享精确读裁剪，证据不缓存原始行，只保留内部主体授权所需范围标志。

- **2026-12-26 18:35 +08 · P1-21/23 · VERIFY/SAVE · 本轮执行者** — 早一版内核目标测试 16 通过，含正式 F1 员工组织分支与 SQL 停止；随后按代码复核补全声明路径不拼接、稳定属性 ID、发布与运行 SQL 主键共用检查、反向物理筛选绑定以及精确/列表字段裁剪。路径和发布就绪用例先各有预期 RED；最新 B1 `117 passed / 94 skipped` 退出 0。最新 B2 已启动全量复跑（本机 PG16/MinIO、预计约 19 分钟，命令见 §3）。遗留连接仍仅样例。

- **2026-12-26 18:35 +08 · P1-23 门户 F · CONTRACT · 本轮执行者** — 正式实例图谱目前只列节点表和边数量，不能看到实际路径或点击复核目标；按最新详细设计补局部路径显示、可点击的实例节点、表格备选与停止说明。只画服务端已返回且端点唯一的边，不造阻断节点。新查询/失败清旧结果，节点点击重新精查，浏览器验收仍受本会话权限约束，先做纯布局单测/类型与隔离构建。写入查询页、图谱组件/布局、查询 API DTO 与相应测试。

- **2026-12-26 22:18 +08 · 设计走读补齐 · CLAIM · 当前会话** — 基线 `main@4c7d656`。上一执行者日志停在 18:35，本机无仍在跑的 B2。用户要求对照原型与详细设计补齐正式实现。写入范围：内核画布发布读、对象绑定读口、漂移双路由、样例拒绝开关、AI 任务列表、反向图谱；门户九入口对应缺口。不接现场，不读 `.env`，不提交。P1-14 继续阻塞。下一条：先改内核读口并补目标测试。

- **2026-12-26 22:19 +08 · 设计走读补齐 · SAVE · 当前会话** — 已落盘画布/接口 `mode=release`、对象绑定读口、漂移双路由字段、样例 `sample-adapters`、AI 任务列表、反向 `worksIn`/`reportedBy`；门户模型数据来源、AI 任务列表、概览检查、查询预览/模拟拒绝、映射筛选、版本差异、审计列与验证页主数据/报障表单。尚未跑本轮 pytest/typecheck/B4。走读剩余：发布画布缺跨域节点、函数/动作发布读仍 404、查询页员工图谱与关联芯片、映射页计数与引自对象、Core 反查、验证页按域能力。下一条：改内核发布读并补门户剩余页。

- **2026-12-26 22:28 +08 · 设计走读补齐 · SAVE · 当前会话** — 已补发布画布跨域节点、`list_kind` 发布读、快照约束；查询页搜索/渠道标签/关联芯片/关系路径与主数据图谱包键；映射页计数与引自对象；模型/画布 Core 反查；验证页按域能力、主数据图谱与报障身份；AI 本地文件与全选可采纳；版本页只读模型与隔离域说明。已加目标集成断言与 e2e 任务列表/渠道标签。即将跑 B1。

- **2026-12-26 22:30 +08 · 设计走读补齐 · RED · 当前会话** — B1：`ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider`，退出 0，**117 通过 / 95 跳过**。B3 typecheck 退出 2：`ai.vue` maxlength 类型、`model.vue` selected 可能为空。下一条：修这两处后复跑 typecheck，再跑目标 B2。

- **2026-12-26 22:33 +08 · 设计走读补齐 · SAVE · 当前会话** — 已修 typecheck 两处。`pnpm typecheck` 退出 0。即将跑目标 B2：草稿发布前 404、发布后画布/函数/绑定、映射未配置与绑定读、AI 任务列表、样例 API 拒绝与员工图谱。

- **2026-12-26 22:36 +08 · 设计走读补齐 · RED · 当前会话** — 目标 B2 退出 1：**2 失败 / 4 通过**。映射种子故障单无解析器被写成 `draftChannel=none`，既有断言仍要 `api`；AI 任务列表 `(%s IS NULL OR ...)` 触发 SQLSTATE 42P18。下一条：未配置改记 `instanceSource`，列表查询去掉空参判断，再复跑失败用例。

- **2026-12-26 22:38 +08 · 设计走读补齐 · GREEN · 当前会话** — 失败用例复跑退出 0，**2 通过**。typecheck 退出 0。下一条：扩跑授权读/发布/绑定/动作/MCP 目标 B2，再 B3 构建、B4、B5。

- **2026-12-26 22:40 +08 · 设计走读补齐 · GREEN · 当前会话** — 目标 B2 扩跑退出 0，**47 通过**（草稿/发布/映射/交换/授权读/绑定/动作/MCP）。B3：`pnpm typecheck` 退出 0；`pnpm --filter @vben/web-antd build:isolated` 退出 0，7856 modules。B5：原型 `node --test` **47 通过**。8787/5177 空闲。即将跑 B4。

- **2026-12-26 22:44 +08 · 设计走读补齐 · RED · 当前会话** — B4 退出 1，Playwright **8 通过 / 2 失败**。AI 用例仍点「数据中台物理表」按钮，页面现为「选择物理表」；缺码图谱停止说明因路径/图谱各渲染一次触发严格定位。B5 浏览器脚本 smoke/scenarios/schema-flow/runtime-workspace/overview 均 PASS。下一条：改 e2e 后复跑 B4。

- **2026-12-26 22:47 +08 · 设计走读补齐 · GREEN · 当前会话** — B4 复跑退出 0，pytest **1 通过**，Playwright **10 通过**。即将跑完整 B2。

- **2026-12-26 23:05 +08 · 设计走读补齐 · VERIFY · 当前会话** — 本轮证据：B1 `117 passed, 95 skipped` 退出 0；完整 B2 `212 passed` 退出 0；B3 typecheck 与 `build:isolated` 退出 0；B4 Playwright `10 passed` 退出 0；B5 原型单测 `47 passed` 且 smoke/scenarios/schema-flow/runtime-workspace/overview 均 PASS。样例闭环覆盖数据来源绑定/漂移、发布画布、AI 任务列表、查询预览与模拟拒绝、映射未配置/引自对象、验证页主数据与报障表单、版本差异与审计列。未接现场，未读 `.env`，未提交。P1-14 继续阻塞；本机样例不等于现场联调。下一条：由未参与本切片的接手者按本页复跑；现场仍等 P1-14。

- **2026-12-27 · 第二次设计走读 · CLAIM · 当前会话** — `main@4c7d656`，保留 23:05 验证前后全部未提交实现。复核九入口、A–H 与工程合同，先核实 P1-21/23 的实际读取差额和相邻映射/验证路径；对开源工程只读，写入限 `apps/` 的已确认缺口、目标测试及台账。现场 P1-14 不变。下一条：复跑 B1，定位语句预览、活动制品、列表数据及浏览器断言。

- **2026-12-27 · P1-21/23/24 · CONTRACT · 当前会话** — B1 117 通过/95 跳过。定位三处真实差额：请求预览固定查未绑定的列且列表预览走精确模板；列表到第 100 行后没有后页；源端变更只对比最近两个采集，在连续同样漂移时掩盖活动制品绑定。第一步扩展 `test_mappings.py` 与 `test_authorized_reads.py`；预览和合成适配器共享有限 SQL 计划，列来自绑定，扩展表仅在需读取时且只走同号，仍不接真实中台。开源参考 `ontobricks/src/back/core/query_limits.py` 的独立边界，不照搬实现或增加依赖。`gh` 本机不可用，Psycopg 官方页工具不可达，沿用已安装 Psycopg 的 `sql` API。下一条：B2 定向运行映射与查询新增断言，留 RED。

- **2026-12-27 · P1-21/23 · RED · 当前会话** — 独立 PG/MinIO 定向运行退出 1，映射预览实际包含未绑定的 `short_description` 等列并连接扩展表；103 行列表首 100 项后未提供下一页。下一条：实现共享映射 SQL 计划及运行端 keyset，重跑同两项。

- **2026-12-27 · P1-21/23/24 · SAVE/RED · 当前会话** — 已落盘共享 SQL 计划、合成适配器限定字段与主体条件、100 行 keyset 和列表审计；B1 118 通过/96 跳过。单独 F1 断言复现同形 S2 两次采集后告警消失，草稿改绑仍影响活动版本（旧实现响应 `items:[]`）。下一条：B2 定向测试映射/新分页/SQL 发布；并继续修复 F1 告警及发布重验。

- **2026-12-27 · 第二次设计走读 · GREEN/CONTRACT · 当前会话** — 定向 B2 三项（映射预览、103 行分页、SQL 发布/激活/拒绝）通过。九入口逐项复查还确认：① 概览校验使用非法版本号、激活状态被误认为本次草稿检查通过；② 版本页固定历史导航、字段差异和上线失败提示不完整，恢复撤销需要禁止覆盖其后编辑，隔离域引用须重验；③ AI 已采纳批次状态与概览计数需同事务，UI 材料变更须作废旧预览；④ 本体模型包/关系检视与全量合规结构导入导出尚有差额；⑤ 查询关联失败需保留原检视，审计跳转类别、治理集合筛选和证据分页仍需核实。P1-14 现场审批不变。当前定向 RED 验证：目录采集后旧报告能否发布、概览现草稿报告、恢复后插入编辑再撤销。

- **2026-12-27 · P1-20/22/26 · SAVE · 当前会话** — F1 双次采集并仅修草稿后，活动漂移告警/映射待发布测试通过；另三项分别观测到旧报告错误发布 200、已上线误报 `sample_pass`、在后续编辑后撤销错误成功 200。已落盘目录报告失效及发布前/注册前重验、概览检查与计数、恢复撤销限制和治理审计。下一条：定向 B2 复跑授权读、发布、恢复、概览、映射及绑定；B3 验证门户检查动作修改。正式浏览器本轮没有新增放行，不把既有 10 项作为本轮证据。

- **2026-12-27 · P1-22 · VERIFY/CONTRACT · 当前会话** — 本轮 B3 typecheck 与隔离生产构建退出 0（Vite 提示 `envFile` 已弃用、隔离目录不自动清理）；B2 原进程仍在跑。恢复切片只改内核恢复逻辑、发布集成测试和台账：预览和确认按历史活对象去检查与联合草稿有依赖的隔离域关系；确认前新建引用须拒绝，草稿/指针不变。下一条：`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_release_sets.py -k restore_rechecks`。

- **2026-12-27 · P1-22/25 · SAVE · 当前会话** — 首次恢复测试因发布夹具使用合成短 actor ID、无法走登记用户的 UUID 外键，未到待测断言；仅在独立库装入隔离域结构，待重跑。AI 另加两条独立回归：确认后批次/概览一致计数；预览后目录采集不完整，确认须拒绝且不落半批。下一条：清理继承 `ONTOCORE_*` 后定向运行 `tests/integration/test_release_sets.py tests/integration/test_exchange.py -k 'restore_rechecks or catalog'`。

- **2026-12-27 · P1-22 · CONTRACT · 当前会话** — 版本只读视图用 `mode=release&releaseSetId=<集合 UUID>`，两包及其关联定义都以同一集合为准；明确指定不存在的快照返回 404，不退回活动或最新版本。旧 `mode=release` 保留兼容。新增 A 已上线、B 已发布未上线的 API 验收；下一条：在独立库执行 `tests/integration/test_release_sets.py -k explicit_history`。

- **2026-12-27 · P1-22/25 · RED · 当前会话** — A 上线时指定历史 B 未返回 `releaseSetId`，现有接口忽略明确集合；AI 落稿后批次仍 `ready`，预览之后目录不完整仍返回确认 200。隔离域测试夹具补齐 `maintainer_key`，待独立重跑。AI 确认保存服务端候选 ID、同事务锁草稿并验候选及目录，概览按同口径过滤已采纳或过期。

- **2026-12-27 · P1-20/21/22/23/26 · VERIFY/RED/SAVE · 当前会话** — 上一切片本机隔离 B2 定向 **31 通过、1 警告、退出 0**（包括过期发布、恢复后插入编辑拒绝撤销、概览当前报告及 F1），不是最新全量。隔离域采用规范命名空间后真 RED：新增外部关系后预览仍 `blocked=false`。AI 候选选择已写入服务端变更快照，确认与计数逻辑已落盘。下一条：独立库跑 `tests/integration/test_exchange.py`，同时修复恢复隔离域保护与历史选择。

- **2026-12-27 · P1-22/25 · SAVE · 当前会话** — 恢复现在按 Core→ITSM 锁定成员，预览/确认/撤销检查隔离关系，成功写入后使校验失效。历史只读 API 已落盘集合 ID、同集合画布导入、稳定 ID 查历史定义。交换测试 3 通过、1 因旧断言误置于新增测试尾部失败；新用例在误置断言前已验证过期拒绝和不落稿。已把旧断言放回原用例。下一条：隔离库运行 `tests/integration/test_release_sets.py tests/integration/test_exchange.py -k 'restore or history or catalog or register'`；门户接历史查询参数并显示恢复冲突/撤销。

- **2026-12-27 · P1-22/25 · GREEN · 当前会话** — 最新定向隔离 B2 `7 passed, 9 deselected, 1 warning`，退出 0；A 上线 B 只读选中、跨成员画布、隔离引用预览/确认、撤销、过期候选和已处理计数回归均通过。开始独立的只读代码审查。同时落盘正式门户历史定位，不启动正式浏览器。

- **2026-12-27 · P1-22/25 · CONTRACT · 当前会话** — 审查确认：AI 全选会丢失物理绑定（对象先占去重键）；部分采纳应继续跟进该批次的最新草稿，但请求原 etag 不得在预览时自动升级；恢复不应在发布任务占用草稿时执行，需按语义而非修订 UUID 判断差异。新增全选落实 `sys_id/name` 两列绑定、刚发布后恢复无净差异两个断言。下一条：隔离运行 `tests/integration/test_release_sets.py tests/integration/test_exchange.py -k 'restore_preview_confirm or catalog_table_and_text'`。读通道审查另记反向遍历、SQL 计划门禁、失败审计与制品重试，均未标完成。

- **2026-12-27 · P1-22/25 · RED · 当前会话** — 本机隔离用例 `bdcgdjli1`：2 failed / 14 deselected；刚发布的等价草稿收到恢复预览 ID；完整表候选写入没有 `sys_id/name` 列绑定。`b7g9xggd1` B3 在 TS2683 停止，未进入构建；Pinia 默认参数已改为函数体取值，待复验。下一条：修改后清空继承的 `ONTOCORE_*`，执行 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_release_sets.py tests/integration/test_exchange.py -k 'restore_preview_confirm or catalog_table_and_text'`。

- **2026-12-27 · P1-22/25 · SAVE · 当前会话** — `semantic_diff.py` 比较不可变定义及类型化配置、忽略技术修订 ID，恢复仅切换变化的定义头，锁内拒绝发布中的草稿；扩断言未变定义保持原修订。AI 仅真实落入属性绑定时占用去重键。下一条：执行上一条隔离回归。

- **2026-12-27 · P1-22/25 · GREEN · 当前会话** — `bh99lzt7l` 退出 0，`3 passed, 13 deselected`（加入 `restore_rechecks`）：恢复预览/确认/撤销、隔离依赖重验、表候选全选绑定。仅 Starlette 已知弃用告警；不计为全量。
- **2026-12-27 · P1-25 · SAVE · 当前会话** — AI 页按归属对象分组，材料/目标/选择变化清旧预览，生成与目录响应守卫，确认完成按稳定 ID 定位；历史任务显示处理状态；浏览器用例已写未跑。下一条：门户目录用既有 pnpm 11 前缀运行 `pnpm typecheck && pnpm --filter @vben/web-antd build:isolated`。

- **2026-12-27 · P1-25 · CONTRACT · 当前会话** — AI 批次签名固化传递导入草稿 ID/etag，取数和写入都不以相同包名代替相同修订。同一批次可以随本批采纳前进，但不得升级请求中的旧 etag。新增正常编辑 Core 后，ITSM 草稿 etag 不变却必须拒绝旧候选确认的用例。下一条：`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_exchange.py -k imported_draft_revision`，先清空继承的 `ONTOCORE_*`。

- **2026-12-27 · P1-25 · RED/SAVE · 当前会话** — Core 合成编辑补齐主键后，`bomog85no` 验证旧 AI 预览错误返回 200（应 409）。已写传递导入修订的生成/预览/确认/列表重验，且预览锁内只能用请求 etag。B3 `bu1wt0ors` 退出 0（Vite 18.19s）；后续将从列表打开的 `pending_review` 正确识别为可采纳，需重跑最终 B3。下一条：清空继承的 `ONTOCORE_*` 后，`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_exchange.py`。

- **2026-12-27 · P1-22 · CONTRACT · 当前会话** — 在固定历史回归补发布接口、对象解析器、关系绑定完整性断言；B 的定义从 B 固化修订读，绝不拿 A 或当前草稿替代。下一条：清空继承的 `ONTOCORE_*` 后，`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_release_sets.py -k explicit_history`。

- **2026-12-27 · P1-25 · GREEN · 当前会话** — `bxfek140y` 退出 0，`test_exchange.py` **5 passed**，含已预览候选遇导入修订变化拒绝确认/重预览，任务不再计待审。
- **2026-12-27 · P1-22 · RED/SAVE · 当前会话** — `b3qyulico` 定向退出 1，历史解析器缺 `keyMap/pageMap`。已把定义接口、解析器和关系绑定接至指定集合的冻结修订，并为老快照按修订 ID 读取接口内容。下一条：本机隔离夹具执行 `tests/integration/test_release_sets.py tests/integration/test_bindings.py -k 'explicit_history or binding or resolver'`。

- **2026-12-27 · P1-22 · CONTRACT · 当前会话** — 联合审阅区分两层：草稿相对实际派生发布快照的净差异，与相对当前运行集合的未生效差异；待上线/曾上线按真实激活治理事件区分。新增「A 在线，B 已发布未激活，草稿由 B 派生」断言。下一条：隔离运行 `tests/integration/test_release_sets.py -k separates_online`。

- **2026-12-27 · P1-22/25 · VERIFY · 当前会话** — 历史与绑定 `bv40f68bt` 退出 0，**8 passed**。门户 `b3qb7qiot` 退出 0，类型检查与隔离构建（22.29s）通过，含 AI 列表重新打开；之后另增版本页两层差异，需再编译。
- **2026-12-27 · P1-22 · RED/SAVE · 当前会话** — `bhv4c6ex5` 失败：刚 fork 的 B 草稿有伪待发布变更。已用相同定义语义分别比较实际派生快照和当前上线集合，历史变更固定在当次发布；曾上线由成功激活事件判定。门户可选择两种对照并查看历史差异。下一条：隔离 `tests/integration/test_release_sets.py -k 'separates_online or explicit_history or restore_preview_confirm'`，并复跑 B1/B3。

- **2026-12-27 · P1-26 · CONTRACT · 当前会话** — 版本「按集合查审计」须打开治理页签并按集合 ID 结构化匹配发布、激活与恢复事件，不把 UUID 当模糊词；保留现有审计角色，普通调用人自己的证据必须在数据库分页前筛。新增实际激活集合可查、未知集合无结果断言。下一条：隔离 `tests/integration/test_engineering.py -k workbench_audit`。

- **2026-12-27 · P1-22 · CONTRACT · 当前会话** — 分项校验允许诊断读，但若草稿相对其派生基线没有净定义差异，发布接口必须拒绝；已上线与草稿之间仍有差异也不能代替待发布净变更。补 `0.1.2` 空变更发布拒绝断言。下一条：隔离复跑 `tests/integration/test_release_sets.py -k separates_online`。

- **2026-12-27 · P1-22/26 · RED/SAVE · 当前会话** — `bcvqa5bt3` 空净变更发布错误返回 200；`bzfa9q71p` 集合过滤仍返回普通变更。已补后端发布门禁、合成换版夹具的真实定义改动；治理审计按集合、激活前后 ID 匹配，证据在分页前限定主体；门户增加审计集合筛选与正确页签。B1 `bmnbrc259` **118 passed, 102 skipped**，两层差异定向 `bhvakog4k` **3 passed** 均为上述最后改动以前的证据。下一条：清空继承的 `ONTOCORE_*`，运行 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_release_sets.py tests/integration/test_confirmed_actions.py tests/integration/test_engineering.py`；复跑 B3。
- **2026-12-27 · P1-22/26 · VERIFY · 当前会话** — 门户 `b8givxhpr` 类型检查与隔离构建退出 0；含版本审阅和治理集合筛选。内核定向 `b83iay778` 仍待任务结果，B4 未运行。

- **2026-12-27 · P1-19 结构交换 · CLAIM/CONTRACT · 当前会话** — 基线 `main/4c7d656`，保留并行回归涉及的既有改动。本步写入只限结构交换、草稿统一变更服务和交换测试；门户与固定历史另接。先验证同一登记包内「两个对象 + 属性 + 关系」仅一次预览和确认、预览不改草稿，末尾无效关系或重名不能静默忽略。复用既有规划/确认和草稿锁；不导入物理绑定、实例路由、域登记或执行内容。参考本机 Open Ontologies 的 plan/apply 分离，不复制第三方代码。下一条：清空 `ONTOCORE_*` 后，`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_exchange.py -k structure_import`。

- **2026-12-27 · P1-19 结构交换 · RED · 当前会话** — `bjfyf1kpn` **3 failed / 5 deselected**：四条只返回首条预览；末尾重名、缺失关系目标均错误返回 200。锁内用单个回滚 savepoint 逐项规划验证，以真实暂态对象供引用解析，退出后只落一笔预览；确认按当前 etag 和导入修订在既有原子写入事务复验。下一条同上，补实现后复跑整份 `test_exchange.py`。

- **2026-12-27 · P1-22/26 · GREEN · 当前会话** — `b83iay778` 发布、确认动作、治理合并回归 **18 passed**，退出 0（511.56s）；空净变更不发布、真实集合审计过滤已覆盖。门户 `b8givxhpr` Vite 20.72s，非浏览器证据。

- **2026-12-27 · P1-19 结构交换 · SAVE · 当前会话** — 首批结构定义输入 schema、引用闭包解析、savepoint 整批预扫、单一确认、依赖草稿 etag 已写。下一条：内核目录清空 `ONTOCORE_*` 后复跑 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_exchange.py`；导出与其余模型定义仍欠。

- **2026-12-27 · P1-19 结构交换 · GREEN/CONTRACT · 当前会话** — `bomdyeflo` **8 passed**（92.93s），整批预览/确认、两个拒绝与旧 AI/注册通过。接着接固定集合导出和能力配置：保留 `format=model` 单包默认，新增 `scope=visible` 返回一组独立包结构；历史各成员来自同一冻结集合，无成员拒绝。下一条：隔离 `tests/integration/test_exchange.py tests/integration/test_release_sets.py -k 'structure_export or explicit_history'`，先看导出回归失败。

- **2026-12-27 · P1-19 结构交换 · RED · 当前会话** — `bw0j7pwnl` **2 failed / 20 deselected**：草稿导出缺 `paramSchema`，历史导出忽略集合。接入可见包、冻结修订和结构定义字段白名单。新增门户合成结构整批确认用例（B4 未放行，未跑）。下一条：实现后原样复跑导出 selector。

- **2026-12-27 · P1-19 结构交换 · SAVE · 当前会话** — 已接可见包与固定集合导出，从准确的冻结修订读函数、动作与规则；关系和能力目标用限定名，原始 SHACL 文本随约束 JSON 返回，不加载或执行。下一条：清空继承 `ONTOCORE_*` 后 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_exchange.py tests/integration/test_release_sets.py -k 'structure_export or explicit_history'`。待验：配置齐全与归属集合；下一小步为导出结构回导及门户接线。

- **2026-12-27 · P1-19 结构交换 · CONTRACT · 当前会话** — 增加可回导配置回归：接口先于对象，属性/关系先于约束，规则先于动作；限定名仅解析目标草稿与 imports，不导入环境、凭据、实例或物理绑定。JSON 在浏览器本地读取后由服务端预览，不执行文本。下一条：隔离 `tests/integration/test_exchange.py -k recreates_interfaces`。

- **2026-12-27 · P1-19 结构交换 · GREEN/RED · 当前会话** — `bws909jau` **2 passed**（52.85s），冻结 A/B 集合与能力/SHACL 导出已验证。回导 `bvzxkdb29` **1 failed**（13.12s），当前 schema 在 `objectTypes.0.interfaces` 拒绝。下一条：补受控声明与依赖顺序后跑整份 `tests/integration/test_exchange.py`。

- **2026-12-27 · P1-19 结构交换 · SAVE · 当前会话** — 单包与可见包集合文件可选定一个已登记目标；支持接口、约束、命名规则与函数/动作各声明的引用解析；导入仍不发布、不执行，成对逆关系/内置接口重建明确阻断，不静默跳过。API 限 512 KiB、500 条。下一条：清空继承 `ONTOCORE_*` 后 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_exchange.py`；随后门户 B3。

- **2026-12-27 · P1-19 结构交换 · GREEN/SAVE · 当前会话** — `b5hw78y0g` **10 passed**（99.29s），含接口、SHACL 文本、Guard、执行配置回读及同名拒绝。门户接文件或粘贴 JSON、锁定草稿、整批预览/确认、冻结范围导出，执行声明的 `roles` 不在预览界面显示。已同步接口契约。下一条：既有 pnpm 11 PATH 下执行 `pnpm typecheck && pnpm --filter @vben/web-antd build:isolated`；内核 B1 同步复跑。Playwright 仍未运行。

- **2026-12-27 · P1-19/25 · VERIFY/CLAIM · 当前会话** — 结构交换后 B1 `bj81z7h7r` **118 passed / 107 skipped**，B3 `bbc6rc472` 退出 0；待浏览器和代码审阅。本步接 AI 拒绝/依赖：只改候选 API/服务/投影、专测和 AI 页，不动结构交换子模块。正常本人拒绝不写模型；被拒绝的前置项让依赖项不可采纳，任务与概览待审数同口径。下一条：隔离内核 `tests/integration/test_exchange.py -k 'rejecting_candidate or partial_candidate'`。

- **2026-12-27 · P1-25 · RED · 当前会话** — 将目录夹具改成正式 `sources[]` 后，`babcqlcmj` **1 failed / 1 passed**；部分采纳正常，拒绝父候选后依赖项仍错误地显示 `ready`。下一步按同批依赖闭包计算可采纳数，并在拒绝操作中复用工作草稿、批次归属与新鲜度检查。下一条：原选择器复跑。

- **2026-12-27 · P1-25 · SAVE · 当前会话** — 候选拒绝收归当前批次本人、可写草稿、目录/导入新鲜度检查，复用草稿与批次锁；详情、列表与概览共用依赖闭包口径，门户可拒绝并移出不可采纳项。下一条：`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_exchange.py`（先清继承环境）。

- **2026-12-27 · P1-19 · VERIFY/CONTRACT · 当前会话** — 结构交换静态审阅发现：撤销须保护新出现的隔离域引用，替换文件失败须清旧内容，JSON 不能经 JS Number 重序列化；只读 reviewer 的导出仍受旧 engineer 路由门槛，继续保留现有授权，单独按权限合同评议。先补撤销依赖回归，之后复验 B3。

- **2026-12-27 · P1-25 / P1-19 · GREEN/CLAIM · 当前会话** — `bskcaflp3` 退出 0，交换/候选集成 **12 passed, 1 warning**（116.70s）。接结构撤销依赖与文件保真，本步仅改动草稿变更持久化/集成测试、结构交换组件/请求及相关测试。基线 `main@4c7d656`，保留工作树。先在内核目录清继承环境后执行 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_exchange.py -k 'undo_structure_import'`，预期证实跨包引用保护缺口；B4 仍未运行。

- **2026-12-27 · P1-19 · RED · 当前会话** — `b5jyyh3ha` 的内部关系整批撤销已通过，正常跨包关系创建后撤销错误返回 200；补齐 Function 夹具 `sideEffect: false` 后 `bpma33p6v` 也在撤销返回 200 处失败。门户 Node 单测缺 `structure-json.ts`（待实现）；B4 不运行。接下来在同一串行化撤销事务中检索撤销后仍存在的定义引用，再复跑选择器。

- **2026-12-27 · P1-19 · SAVE · 当前会话** — 撤销先核对原变更头，再按撤销后头检查同草稿及递归导入方的活定义引用；同批要删的关系和属性不阻断整批撤销。`impact_blocked` 不返回其他包详情。下一条：隔离库 `tests/integration/test_exchange.py -k 'undo_structure_import'` 复验。

- **2026-12-27 · P1-19 · GREEN/SAVE · 当前会话** — `bv7vqn7rx` 退出 0，整批撤销及跨包关系/Function 保护 **3 passed**（33.29s）；`node --test apps/portal-web/apps/web-antd/tests/structure-json.test.mts` 从根目录等价运行 **3 passed**。门户上传/下载保留 JSON 原文，坏替换清旧数据；已补本机隔离 Playwright 用例，仍未运行。下一条从 `apps/portal-web` 按 B3 执行 `pnpm typecheck && pnpm --filter @vben/web-antd build:isolated`。

- **2026-12-27 · P1-21 · CLAIM · 当前会话** — 把恢复的隔离域检查从仅关系扩展到能力等结构引用；范围仅 `app/release/restore.py`、共享 `draft_references.py`、`tests/integration/test_release_sets.py`。下一条：内核清继承环境后 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_release_sets.py -k 'restore_rechecks_isolated_reference and function'`，预期旧代码漏拦截 Function 引用。

- **2026-12-27 · P1-22 · RED/SAVE · 当前会话** — 上条恢复任务编号应为 P1-22。`b137hxs4x` **1 failed**（51.27s），隔离域新增 Function 引用后预览仍未阻断；已让恢复预览/确认/撤销复用 `referenced_removals`。门户 B3 `bal2bw5y3` 退出 0（Vite 18.07s），含候选拒绝与原文结构传送。下一条内核清继承环境后 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_release_sets.py -k 'restore'`。

- **2026-12-27 · P1-19 · CLAIM · 当前会话** — 走读 Studio 交互 §本体树及 `GET /spaces`：补包检视器、按名搜索当前包对象/属性/关系、稳定定位；`activeScenarios` 与 `releaseTag` 不能继续固定空值。范围 `app/modeling.py`、`test_release_sets.py` 的新空间摘要测试、门户模型树/包检视器与 store DTO。只取活动冻结摘要，不发角色、不扩大运行权限。内核下一条 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_release_sets.py -k 'spaces_report'`（先清继承环境）。

- **2026-12-27 · P1-22/19 · GREEN/RED/SAVE · 当前会话** — `bblw2ae8e` 恢复全选择器 **3 passed**（116.82s）；`bgij8hnks` **1 failed**（41.85s），已激活集合仍返回 `releaseTag: null`。现从活动指针与冻结成员取标签、冻结场景及对应修订摘要（不含角色、无草稿回退）；下一条复跑 `test_release_sets.py -k 'spaces_report'`。本体树 Node 测试曾因缺搜索模块失败，已补实现待复验。

- **2026-12-27 16:10 +08 · P1-19 及剩余本地门户 · CLAIM · 当前会话** — 基线 `main@4c7d656`。保留全部未提交与未跟踪实现。上一执行者停在 P1-19 本体树/包检视器，`model.vue` 已 import `ModelTree`/`PackageInspector` 但模板未接线。本批写入：台账、`model.vue` 接线、查询关联失败保留检视、审计翻页、概览差异数，以及对应测试。不接现场，不读 `.env`，不提交。证据：未跑。接着做：清继承环境后复跑 `tests/integration/test_release_sets.py -k spaces_report`。

- **2026-12-27 16:20 +08 · P1-19 · GREEN/RED · 当前会话** — 内核目录清继承 `ONTOCORE_*` 后 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_release_sets.py -k 'spaces_report'` 退出 0，**1 passed**（32.28s）。仓库根 `node --test apps/portal-web/apps/web-antd/tests/model-tree.test.mts` 退出 1，**1 failed / 1 passed**：搜 ` INCIDENT ` 得到两个 `type-1`，属性路径 `Incident.ticketNo` 被对象名子串命中。下一条：属性搜索只在查询含 `.` 时匹配 `owner.localName`，然后复跑同一 Node 测试。

- **2026-12-27 16:40 +08 · P1-19/23/26 · SAVE · 当前会话** — Node 测试复跑 **2 passed**。已写：属性搜索、`model.vue` 接通 `ModelTree`/`PackageInspector` 与域默认路由、查询关联失败保留原检视、审计单关键词+游标翻页、概览 `draftDiffCount`、验证页结构化回执、映射左侧包默认路由、图画布端点跳转。即将复跑 B1、B3 与定向 B2。B4 未跑。

- **2026-12-27 16:48 +08 · P1-19/26 · GREEN/RED · 当前会话** — B1 `ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider` 退出 0，**118 passed / 114 skipped**。B3 `pnpm typecheck` 退出 2：`model.vue` 未使用的 `propertyRows`。下一条：去掉未使用计算属性后复跑 `pnpm typecheck && pnpm --filter @vben/web-antd build:isolated`。

- **2026-12-27 16:55 +08 · 剩余本地实现 · CLAIM · 当前会话** — 基线 `main@4c7d656`。保留全部未提交与未跟踪实现。上一执行者停在隔离 UI 冒烟。本批写入：台账、`modeling.py` 能力列表执行字段、`model.vue` 对象动作/规则登记、`query.vue` 未选对象提示、`verify.vue` 能力定位、映射调用记录操作者列。不接现场，不读 `.env`，不提交。证据：隔离冒烟在丢弃 Vite 标准输出后，`working-copy`/`canvas` 返回 200。查询页未等运行对象就绪即点查询。下一条：补 `function_list_exposes_bind_targets` 后跑该选择器。
- **2026-12-27 16:58 +08 · P1-19 · RED · 当前会话** — `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_draft_model.py -k 'function_list_exposes_bind_targets'` 退出 1：列表项缺 `adapter`。下一条：在 `list_kind` 补执行字段后复跑。
- **2026-12-27 17:08 +08 · P1-19 · GREEN/SAVE · 当前会话** — 同上选择器复跑退出 0，**1 passed**。`list_kind` 现返回函数/动作/规则执行字段，发布态规则不再误用约束列表。门户对象动作页可登记函数/动作并跳验证，规则页可登记命名规则。B3：`pnpm typecheck && pnpm --filter @vben/web-antd build:isolated` 退出 0，7865 modules。下一条：隔离 UI 冒烟，然后 B1 与定向 B2。
- **2026-12-27 17:09 +08 · P1-21/23 · RED/GREEN · 当前会话** — 隔离冒烟在 5188 通过；B1 **118 passed / 115 skipped**；B3 通过。定向 B2 曾退出 1，**2 failed / 43 passed**（760s）：SQL 路由用例重复创建 `reporterCode`；MCP 上下文包仍断言 Incident 属性仅 `ticketNo`。已改为复用已发布 `reporterCode`，并断言上下文包含 `ticketNo`/`assigneeCode`/`reporterCode`。两条失败用例复跑退出 0，**2 passed**（113.94s）。下一条：定向 B2 全集。长命令先记录再跑。
- **2026-12-27 17:24 +08 · P1-21/23 · GREEN/SAVE · 当前会话** — 定向 B2 复跑退出 0，**45 passed**（803.78s）。已补检视器函数调用与动作三级确认；草稿修订 `update_property`/`update_object_type`/`update_business_rule` 及门户编辑表单已落盘。B3 `pnpm typecheck` 退出 0。下一条：内核清继承环境后跑 `tests/integration/test_draft_updates.py tests/integration/test_draft_model.py`。长命令先记录再跑。
- **2026-12-27 17:27 +08 · P1-19 · GREEN/SAVE · 当前会话** — `test_draft_updates.py` + `test_draft_model.py` 退出 0，**21 passed**（147.40s）。B1 **118 passed / 120 skipped**。Node 树/结构 JSON **5 passed**。B3 typecheck + isolated build 退出 0，7865 modules。已改 e2e：新增属性定位到对应表单，并补语义预览与检视器只读调用。5177/8787 空闲。下一条：官方 B4 `PLAYWRIGHT_CHANNEL=chrome ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider -s tests/integration/studio_browser.py`。长命令先记录再跑。
- **2026-12-27 17:33 +08 · P1-19/23/24/25 · RED · 当前会话** — 官方 B4 Chrome 退出 1，Playwright **6 failed / 8 passed**（3.9m）。失败：`预览属性` 子串命中「预览属性修改」；动作页签切换时重拉能力列表导致「▶ 调用」尚未出现；坏 JSON 替换后编辑器未清空；AI 采集未完成即选表；映射连接表在刷新完成前断言。映射集成 `test_mappings.py` 退出 0，**1 passed**。已按上述原因改门户与 e2e。下一条：复跑官方 B4。
- **2026-12-27 17:42 +08 · P1-19 · RED/SAVE · 当前会话** — 官方 B4 Chrome 复跑退出 1，Playwright **12 passed / 2 failed**（4.3m）。前一轮 6 条已过。剩余失败：检视器只读调用提交按钮实际名为「调 用」；结构导出确认按钮实际名为「下 载」。已按带空格 exact 名改 e2e。坏 JSON 清空额外给编辑器加了 remount key。下一条：复跑官方 B4。长命令先记录再跑。
- **2026-12-27 17:46 +08 · P1-19 · GREEN · 当前会话** — 官方 B4 `PLAYWRIGHT_CHANNEL=chrome ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider -s tests/integration/studio_browser.py` 退出 0，pytest **1 passed**，Playwright **14 passed**（3.2m）。未勾 P1-21/23 出口，本轮未复跑 B2。下一条：认领 IX-03 草稿软删。
- **2026-12-27 17:50 +08 · P1-19 IX-03 · CLAIM · 当前会话** — 基线 `main@4c7d656`。保留全部未提交实现。范围：草稿预览删除种类、引用阻断、检视器/画布删除入口、`test_draft_deletes.py`、契约 §12.6。不接现场，不提交。证据：删除种类尚未登记，预览应失败。下一条：写 RED 测试后跑 `tests/integration/test_draft_deletes.py`。
- **2026-12-27 17:54 +08 · P1-19 IX-03 · RED · 当前会话** — `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_draft_deletes.py` 退出 1，**4 failed**（28.60s）。预览 `delete_*` 返回 400 `validation_error`。下一条：登记删除种类并实现软删与引用阻断。
- **2026-12-27 18:05 +08 · P1-19 IX-03 · GREEN/SAVE · 当前会话** — 同上选择器复跑退出 0，**4 passed**（34.29s）。已登记删除种类，对象软删连带本包属性，引用残留返回 `impact_blocked`。门户检视器与画布已加预览删除入口，隔离 e2e 补「草稿可确认删除未引用对象」。下一条：B3 typecheck + isolated build。
- **2026-12-27 18:10 +08 · P1-19 · GREEN · 当前会话** — B3 PATH 前置 pnpm 11 后 `pnpm typecheck && pnpm --filter @vben/web-antd build:isolated` 退出 0，7865 modules。确认路径已按级联删除逐项记录前像。下一条：复跑 `test_draft_deletes.py test_draft_updates.py test_draft_model.py`。长命令先记录再跑。
- **2026-12-27 18:14 +08 · P1-19 · GREEN · 当前会话** — 内核清继承环境后 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_draft_deletes.py tests/integration/test_draft_updates.py tests/integration/test_draft_model.py` 退出 0，**25 passed**（162.24s）。下一条：官方 B4。长命令先记录再跑。
- **2026-12-27 18:20 +08 · P1-19 · RED/SAVE · 当前会话** — 官方 B4 退出 1，Playwright **14 passed / 1 failed**（3.9m）。原 14 条通过。新增删除用例卡在新建对象「预 览」两字按钮。已改 e2e 定位。下一条：复跑官方 B4。长命令先记录再跑。
- **2026-12-27 18:26 +08 · P1-19 · RED/SAVE · 当前会话** — 官方 B4 复跑退出 1，仍 **14 passed / 1 failed**（3.4m）。新建对象在草稿加载完成前可点，预览报「请先打开可编辑的草稿」。已在未就绪时禁用预览，e2e 先等 Incident 出现。下一条：B3 后复跑官方 B4。
- **2026-12-27 18:32 +08 · P1-19 · GREEN/SAVE · 当前会话** — 官方 B4 退出 0，pytest **1 passed**，Playwright **15 passed**（3.4m）。已删临时冒烟文件。对象修订会丢掉同义词，现从父修订复制 `synonyms`，并允许显式改同义词。下一条：跑同义词回归、B1、B3 与定向 B2。
- **2026-12-27 18:36 +08 · P1-19 · RED · 当前会话** — 同义词回归退出 1：修订行不可变，确认时 UPDATE `synonyms` 触发 `0A000`。已改为插入新修订时带上同义词。下一条：复跑草稿更新/删除/模型测试。
- **2026-12-27 18:40 +08 · P1-19 · GREEN · 当前会话** — `test_draft_updates.py test_draft_deletes.py test_draft_model.py` 退出 0，**26 passed**（175.98s）。B3 typecheck + isolated build 退出 0，7865 modules。下一条：B1。
- **2026-12-27 18:42 +08 · P1-19 · GREEN · 当前会话** — B1 `ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider` 退出 0，**118 passed / 125 skipped**。下一条：定向 B2 `test_draft_model.py test_authorized_reads.py test_mcp_transport.py test_engineering.py test_exchange.py`。长命令先记录再跑。
- **2026-12-27 18:55 +08 · P1-21/23 · GREEN · 当前会话** — 定向 B2 同上文件集退出 0，**45 passed**（781.46s）。同义词门户已改，下一条：官方 B4。长命令先记录再跑。
- **2026-12-27 18:31 +08 · P1-19 · GREEN · 当前会话** — 官方 B4 `PLAYWRIGHT_CHANNEL=chrome ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider -s tests/integration/studio_browser.py` 退出 0，pytest **1 passed**，Playwright **15 passed**（3.4m）。同义词编辑未破坏既有浏览器路径。未勾 P1-21/23 出口。下一条：对照设计核对仍可本地实现的缺口。
- **2026-12-27 18:36 +08 · P1-22/19 剩余本地 · CLAIM · 当前会话** — 基线 `main@4c7d656`。保留全部未提交实现。写入：`semantic_diff.py`、`service.py` 差异字段与 `baseReleaseSetId`、版本页筛选/分组/定位、模型页属性物理列与关系检视、画布关系绑定摘要、`test_release_sets.py`、契约说明、本台账。不接现场，不读 `.env`，不提交。证据：差异里同义词/定义变化目前只留下空前后值；版本页无筛选和定位。下一条：补 `review_exposes` 断言后跑该选择器。
- **2026-12-27 18:38 +08 · P1-22 · RED · 当前会话** — `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_release_sets.py -k 'review_exposes'` 退出 1，**1 failed**（34.96s）。差异成员缺 `baseReleaseSetId`。下一条：写出字段前后值与派生集合定位后复跑。
- **2026-12-27 18:42 +08 · P1-22/19 · GREEN/SAVE · 当前会话** — 同上选择器加 `review_separates` 复跑退出 0，**2 passed**（67.77s）。差异现回显同义词前后值，删除项带派生集合 ID。版本页可按新增/修改/删除筛选并定位；模型属性表显示物理列，选中关系可看绑定摘要并改基数/删除。下一条：B3 typecheck + isolated build。
- **2026-12-27 18:45 +08 · P1-19/22 · GREEN · 当前会话** — B3 `pnpm typecheck && pnpm --filter @vben/web-antd build:isolated` 退出 0，7865 modules。下一条：B1，然后 `test_release_sets.py` 全集。长命令先记录再跑。
- **2026-12-27 18:46 +08 · P1-19 · GREEN · 当前会话** — B1 `ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider` 退出 0，**118 passed / 126 skipped**。下一条：`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_release_sets.py`。长命令先记录再跑。
- **2026-12-27 18:53 +08 · P1-22 · GREEN · 当前会话** — `test_release_sets.py` 退出 0，**16 passed**（418.30s）。下一条：确认 5177/8787 空闲后跑官方 B4。长命令先记录再跑。
- **2026-12-27 18:58 +08 · P1-22 · RED · 当前会话** — 官方 B4 退出 1，Playwright **15 passed / 1 failed**（3.6m）。新增版本审阅用例按 exact「新增」定位，实际按钮名为「新 增」。已改 e2e。下一条：复跑官方 B4。长命令先记录再跑。
- **2026-12-27 19:03 +08 · P1-19/22 · GREEN · 当前会话** — 官方 B4 退出 0，pytest **1 passed**，Playwright **16 passed**（3.5m）。下一条：浏览器核对版本上线对照、属性物理列和关系检视，并继续收口仍可本地实现的缺口。
- **2026-12-27 16:09 +08 · 剩余本地缺口 · CLAIM · 当前会话** — 基线 `main@4c7d656`。保留全部未提交实现。范围：绑定列表 `revisionId`、`delete_data_binding` 预览/确认/撤销、对象数据来源解除绑定、`column_added` 登记为新属性、查询列表已发布字段、对应测试与契约。不接现场，不读 `.env`，不提交。证据：绑定项尚无 `revisionId`，删除种类未登记。下一条：清继承环境后跑 `tests/integration/test_draft_deletes.py -k delete_data_binding`。
- **2026-12-27 16:18 +08 · 剩余本地缺口 · GREEN · 当前会话** — 同上选择器退出 0，**1 passed**（13.19s）。已登记 `delete_data_binding`，绑定列表回传 `revisionId`；绑定中的属性删除返回 409；解除后属性保留，撤销可恢复。门户数据来源可预览解除绑定，新增列可填入新属性表单。查询列表回传已发布 `fields`。下一条：补对象样例抽屉并跑 `test_draft_deletes.py`、`test_bindings.py -k samples` 与查询列表选择器。
- **2026-12-27 16:28 +08 · 剩余本地缺口 · GREEN/RED · 当前会话** — `test_draft_deletes.py` + 样例脱敏 + 查询列表 **7 passed**（99.96s）。B1 **118 passed / 127 skipped**。B3 typecheck 退出 2：`SampleDrawer.vue` 跳转说明可能为空。已改可选链。下一条：PATH 前置 pnpm 11 后重跑 `pnpm typecheck && pnpm --filter @vben/web-antd build:isolated`。
- **2026-12-27 16:32 +08 · 剩余本地缺口 · GREEN · 当前会话** — B3 PATH 前置 pnpm 11 后 typecheck + isolated build 退出 0，7867 modules。对象检视器已加样例抽屉，样例字段去掉姓名类键，缺处理人编码标停止。5177/8787 空闲。下一条：官方 B4。长命令先记录再跑。
- **2026-12-27 16:41 +08 · P1-21/23 · GREEN · 当前会话** — 官方 B4 退出 0，pytest **1 passed**，Playwright **16 passed**（3.5m）。样例抽屉与物理列断言已过。下一条：审计表缺失时只读请求失败关闭；补 MCP/REST 同引擎 SQL 失败不换渠，以及列表上下限。
- **2026-12-27 16:48 +08 · P1-21/23 · GREEN · 当前会话** — `test_workbench_audit_and_trace_lookup` + `test_mcp_transport.py` + `test_query_browse_lists_graph_and_limits` 退出 0，**4 passed**（186.18s）。审计表缺失时读取返回 `503 dependency_unavailable`；MCP 与 REST 在 SQL 失败时同码拒绝。B1 **118 passed / 128 skipped**。下一条：`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_authorized_reads.py tests/integration/test_mcp_transport.py tests/integration/test_engineering.py`。长命令先记录再跑。
- **2026-12-27 16:58 +08 · P1-21/23 · GREEN · 当前会话** — 定向 B2 同上文件集退出 0，**15 passed**（580.70s）。e2e 已补「列出故障单」。下一条：确认 5177/8787 空闲后跑官方 B4。长命令先记录再跑。
- **2026-12-27 19:23 +08 · P1-21/23 · VERIFY · 当前会话** — 官方 B4 退出 0，pytest **1 passed**，Playwright **16 passed**（3.5m）。本轮证据：B1 **118 passed / 128 skipped**；B3 typecheck + isolated build 退出 0，7867 modules；定向 B2 `test_authorized_reads.py test_mcp_transport.py test_engineering.py` **15 passed**（580.70s）；B4 覆盖样例抽屉、物理列、版本筛选、列出故障单、完整单号、两跳与缺码停。查询页无自由 SQL/选渠。P1-21/23 出口勾选。P1-27/P1-14 保持未勾。未提交。下一条：P1-27 冷交接，不接现场。

- **2026-12-27 · P1-21 · CLAIM/CONTRACT · 当前会话** — 在 `main@4c7d656` 保留前轮工作树和 B4 证据。重新对照 ADR-005 与接口 §4.2：发布仅验主键，尚未用运行 SQL 编译器核对全量物理映射；反向 `reportedBy`/`worksIn` 尚未全走已发布关系绑定和受控查询。先只写 `validator.py`、`read_plan.py` 和 SQL 门禁测试；以 `deepseek/project/github-refs/ontobricks/src/back/core/query_limits.py` 为只读边界参考，不搬运代码。下一条在内核目录 `ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider tests/test_read_routing.py`（先清继承环境）。

- **2026-12-27 · P1-21 · RED/GREEN · 当前会话** — K 下先清继承 `ONTOCORE_*`。`ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider tests/test_read_routing.py`：**1 failed / 7 passed**，无关物理表误通过；`validator.py` 改为复用运行编译器并补逻辑主键检查，`release/service.py` 门禁策略升为 `p1-07-2`（旧未消费报告须重验，已登记制品不变）。同命令追加 `tests/test_release_gates.py tests/test_release_compiler.py`：退出 0，**13 passed**（0.24s）。下一条本机隔离 B2：`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_authorized_reads.py -k sql`。

- **2026-12-27 · P1-21/23 · CLAIM/CONTRACT · 当前会话** — 认领反向分支，范围 `runtime/authorized.py`、`runtime/read_permissions.py`、两个样例适配器、只读 SQL 计划、对应测试与 §4.2。沿已发布正向绑定反查：`assignedTo`/`reportedBy` 复用 `query_incidents`，须声明对应过滤映射；`worksIn` 仅在目标 Employee 登记 `list_employees_by_org` 且场景授权时走受限 API，不开放无条件员工列表。每分支取上限加一供框架报告截断；失败不换渠、不伪装为空。SQL 定向 B2 已启动 `b6ch492rk`；反向 RED 在 K 下 `ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider tests/test_reverse_graph_reads.py`。

- **2026-12-27 · P1-21/23 · RED · 当前会话** — 上一条反向单测 **10 failed / 3 passed**：无发布绑定/过滤/列表授权仍返回节点，两个分支截断未报告。已修 SQL 路由夹具补 `scope=object`，不将修正前的 SQL 夹具失败当作证明；重跑同命令核对 SQL 后再补实现。

- **2026-12-27 · P1-21/23 · SAVE/GREEN · 当前会话** — 修正路由夹具后的 RED **9 failed / 4 passed**，确认漂移曾被吞、无声明仍返回节点、截断缺失。`authorized.py/read_permissions.py` 改为登记绑定、场景授权和按渠筛选，`reportedBy` 的 SQL 筛选与本人范围分别使用占位参数；`worksIn` 用 `core.list_employees_by_org`，没有开放员工通用列表。K 下清继承环境后 `ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/test_reverse_graph_reads.py tests/test_graph_paths.py tests/test_read_routing.py tests/test_release_gates.py tests/test_release_compiler.py` 退出 0，**27 passed**。上一条 SQL 定向 B2 `b6ch492rk` 退出 0，**3 passed / 7 deselected**（176.23s，Starlette deprecation）。接着补真实模型发布/激活后的本机反向两跳，仅写 `tests/integration/test_authorized_reads.py` 和接口 §10.1。

- **2026-12-27 · P1-21/23 · SAVE · 当前会话** — 已加 TestClient 真实发布/激活夹具并同步接口 §10.1；下一条 K 下先清继承 `ONTOCORE_*`，`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_authorized_reads.py -k 'reverse_graph or employee_graph or query_browse'`。仅本机隔离 Docker。

- **2026-12-27 · P1-22 · CLAIM/CONTRACT · 当前会话** — `release/service.py` 在联合登记前按包+版本写不可变字节；第二个成员上传失败后同版本重试生成新清单，却碰撞第一次残留路径。认领 `release/service.py`、`tests/integration/test_release_sets.py` 和 MinIO/接口/治理制品契约。新的包制品目录加分配好的 `releaseId`；激活按数据库登记地址回读并兼容旧目录；同版本成功登记仍只允许一次，不删除或覆盖任何历史/失败制品。先扩展双成员失败用例，K 清继承 `ONTOCORE_*` 后 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_release_sets.py -k second_member_upload_failure`。反向本机集成 `bmxymunsy` 仍在运行，写入范围不重叠。

- **2026-12-27 · P1-22 · RED · 当前会话** — `bm2gdg94u` 上一条命令退出 1，**1 failed / 15 deselected**（80.07s）：首次失败无半套登记，但恢复适配器后同一校验报告重试仍 `409 publish_blocked`，不可覆盖第一次 Core 制品。接着按 releaseId 隔离包目录，保持旧路径可回读。

- **2026-12-27 · P1-22 · SAVE / P1-21/23 · GREEN · 当前会话** — `bmxymunsy` 定向反向 B2 退出 0，**4 passed / 7 deselected**（309.12s），包含真实发布激活后的 API 反查两跳。P1-22 已改新包目录按 `releaseId` 隔离、激活按登记 URI 接受旧目录与新目录两种格式；旧版本兼容加入切回测试。下一条 K 下清继承 `ONTOCORE_*` 后 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_release_sets.py -k 'second_member_upload_failure or publish_does_not_activate or activate_rollback'`。反向只读评审还需核对列表适配器登记及候选截断在精确复核掉行时的标识。

- **2026-12-27 · P1-21/23 · CLAIM/CONTRACT · 当前会话** — 针对只读评审补三条：Incident 业务 API 列表校对登记的适配器，分支截断根据候选窗口而非精确复核后数量，混合遍历保留 SQL 起点 `asOf`。另直接断言两个报告人 SQL 占位条件。仅写 `authorized.py`、`graph_paths.py` 及对应内核测试；K 清继承环境后 `ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/test_reverse_graph_reads.py tests/test_graph_paths.py`。P1-22 三条隔离集成已启动 `b5yfntp80`，制品契约已同时更新。

- **2026-12-27 · P1-22 · GREEN / P1-21/23 · RED · 当前会话** — `b5yfntp80` 退出 0，**3 passed / 13 deselected**（127.25s）：中途上传失败可用原有效报告重试，制品保留原字节，旧目录上线/新目录上线/切回旧目录成功。反向评审用例上一条定向 B1 **4 failed / 14 passed**，分别确认两个候选窗口掉行丢失截断、未登记适配器仍读取、SQL 起点缺 `asOf`。接着修这四项后复跑该 B1，再跑完整无容器回归。

- **2026-12-27 · P1-21/23 · SAVE/GREEN/CLAIM · 当前会话** — 反向评审定向 B1 退出 0，**18 passed**；候选截断独立保留，API 列表必须匹配登记适配器，混合遍历返回起点 `asOf`。已为 B2 两跳加入正式发布 SQL `reporter_by` 与渠道断言。认领样例拒绝隔离：原型查询拒绝仅作用于当前模拟；正式页面每次改内核全局旗标，普通查询也会改动其他会话。范围 `api/runtime.py`、`runtime/authorized.py`、查询 UI/API 客户端及授权读取测试和契约。只对门户三个只读查询入口支持 `X-OntoCore-Sample-Fault: api|sql`，按已上线通道匹配后才模拟拒绝；无全局设置口、不改 REST Function/MCP 形状及 Action。下一条 K 下清继承 `ONTOCORE_*` 后 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_authorized_reads.py -k sample_fault`（先改断言再执行）。

- **2026-12-27 · P1-23 · CLAIM/CONTRACT · 当前会话** — 同页「预览请求」当前调用限建模角色的 `/data-mappings/request-preview`，已授权运行读者会被 403；现有 live 分支也不检查业务场景。保留建模预览权限不放宽，门户使用独立只读 `/runtime/request-preview`，按当前集合、场景、读法和发布通道生成占位模板，不执行、不接客户端路由。仅写查询 UI/API 及 `runtime/authorized.py`、`api/runtime.py`、授权集成测试与契约，样例拒绝 RED `bbv468oxu` 仍进行中。预览 RED 加断言后 K 清继承环境运行 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_authorized_reads.py -k runtime_request_preview`。

- **2026-12-27 · P1-23 · RED · 当前会话** — 样例拒绝定向 B2 `bbv468oxu` 退出 1，**2 failed / 11 deselected**（119.36s）：API 和 SQL 都忽略本次拒绝标志并实际读出合成样例。预览定向 RED `bfj9c3b6p` 已启动，等待后再新增预览实现。P1-22 制品差量独立代码评审未发现问题；`git diff --check` 通过（有行尾换行提示），本机 `py -3.12 -m coverage --version` 缺模块，不宣称覆盖率达标。

- **2026-12-27 · P1-23 · RED · 当前会话** — `bfj9c3b6p` 运行预览测试退出 1，**1 failed / 13 deselected**（58.71s），普通运行读者没有面向其角色的预览入口（404）。补框选范围内的预览入口、场景和读法检查，SQL 模板包含已证明可下推的本人条件，但不含人编码。

- **2026-12-27 · P1-21/23 · SAVE · 当前会话** — 已落盘运行请求内样例拒绝与预览端点，撤除进程级样例开关路由。运行预览与建模预览分别授权；已发场景和读法不可由客户端替换。下一条 K 下清继承 `ONTOCORE_*` 后 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_authorized_reads.py -k 'sample_fault or runtime_request_preview or reverse_graph'`；门户客户端尚待切换。

- **2026-12-27 · P1-23 · SAVE · 当前会话** — 门户已切独立运行预览，查询/列表/展开只发该次样例拒绝头，不再调用全局设置。接口 §10.1 更新，正式浏览器 spec 已补预览、模拟拒绝和取消后恢复断言；本次不绕过 B4 的既有权限拒绝，不宣称浏览器已复跑。内核 B2 `bnzynbvml` 进行中。下一条：K 先清继承 `ONTOCORE_*`，`ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider`；门户前置本机 pnpm 11 PATH，执行 `pnpm typecheck && pnpm --filter @vben/web-antd build:isolated`。

- **2026-12-27 · P1-23 · GREEN/CLAIM · 当前会话** — `bnzynbvml` 退出 0，**5 passed / 9 deselected**（260.44s）：请求级 API/SQL 拒绝、下次正常、越渠无效、预览权限/占位符、API/SQL 反向两跳。`b4awnnfti` B1 **137 passed / 132 skipped**（4.38s）。F 流程补终态追踪：已完成场景与读法授权的精确查询未命中/读取失败缺审计，列表/图谱起点源站失败也无可复制追踪号。仅写授权运行、治理错误 DTO、查询页与对应测试及接口；记录类型/通道/结果码，不记失败输入键或行内容，不把失败变成命中；未建立可信场景的拒绝不写业务核验。下一条 K 清继承 `ONTOCORE_*`，`ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/test_reverse_graph_reads.py -k terminal_read`。

- **2026-12-27 · P1-23 · RED / B3 · GREEN · 当前会话** — 终态追踪定向 B1 **2 failed / 17 deselected**：精确未命中没有审计行，拒绝没有追踪号。B3 `bxq0j1yem` 退出 0，typecheck + isolated build（7867 modules，19.54s）。接着将可追踪读取失败通过 REST/MCP 既有 `details` 返回追踪号，并接门户复制/定位；实际证据只在 PostgreSQL 审计，运行证据查询不伪造行。范围追加 `app/api/{governance,mcp}.py`、`app/model/draft_changes.py` 作为错误信封回传。

- **2026-12-27 · P1-23 · CONTRACT · 当前会话** — 只读评审确认预览需要遵守字段可见范围：使用与结果同一业务键/字段规则。当计划包含场景未授权展示的列（包括所有必要的筛选绑定）时，只返回概述，不返回任何物理模板。场景先校验，再比较集合；未知/场景外 ID 同样拒绝。门户预览按类型、方式、场景、集合失效，过期请求不能覆盖当前预览。追加测试后 K 用 `ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/test_reverse_graph_reads.py -k preview` 复现字段遗漏。

- **2026-12-27 · P1-21/23 · RED/GREEN · 当前会话** — 受限字段预览 RED **1 failed / 19 deselected**；已限制物理模板可见性。含终态审计和反向的定向 B1 `tests/test_reverse_graph_reads.py tests/test_graph_paths.py` **21 passed**（0.40s）。加真实失败/未命中审计读回与 REST/MCP 追踪号断言。下一条 K 下清继承 `ONTOCORE_*` 后 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_authorized_reads.py tests/integration/test_mcp_transport.py -k 'sample_fault or runtime_request_preview or reverse_graph or share_sql_failure'`。无现场连接。

- **2026-12-28 · P1-23 · CLAIM/SAVE · 当前会话** — 核对 `main` / `4c7d656`，保留全部现有改动。上次 `bm6ww8mtt` 在会话结束时被停止，无退出码/计数；不把部分输出计作通过。查询页已补终态失败/空结果追踪与审计链接、运行集合切换清除旧详情、预览按对象/场景/集合/读法失效。当前先跑独立检查：K 清继承 `ONTOCORE_*` 后 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_authorized_reads.py tests/integration/test_mcp_transport.py -k 'sample_fault or runtime_request_preview or reverse_graph or share_sql_failure'`；另用 `ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider` 复跑 B1；门户以 pnpm 11 执行 `pnpm typecheck && pnpm --filter @vben/web-antd build:isolated`。期间仅核对 A–H/F1、接口契约，不改运行中的测试输入。B4 既有权限拒绝不绕过；P1-14 不接现场。

- **2026-12-28 · P1-23 · GREEN/BLOCK · 当前会话** — 本轮 B1 **140 passed / 132 skipped**，1 条 Starlette 弃用警告（2.80s）。`bb8wqu7ss` 退出 1，**6 项在夹具启动阶段报错、10 未选中**：`docker --context desktop-linux version --format '{{.Server.Version}}'` 返回 1，未执行测试体。B3 `bpcgjccq0` 在切换工作目录时退出 1，未进入构建；从绝对路径重跑。接着用同一本机 Docker context 检查服务状态，不读取环境文件，不切远端 context。

- **2026-12-28 · P1-23 · CONTRACT/BLOCK · 当前会话** — 本机 `desktop-linux` 缺 Docker Desktop Linux 引擎管道；尝试 `docker desktop start --timeout 90` 只启动本机 Desktop，不改 context、不停其他服务，再复测引擎。B3 绝对路径重跑为 `b0fduzyyf`。F 走读确认列表虽回传 traceId，但只有存在实例详情时才渲染；一跳路径未复用图谱审计链接/截断提示。补查询页展示和可执行合成测试，避免把列表、详情、展开三种不同证据混成一条。写入范围仅查询页面、对应测试/API DTO 与接口契约。

- **2026-12-28 · P1-23/26 · CONTRACT · 当前会话** — Docker Desktop 启动 `bezkg6w4i` 退出 0；B2 使用同一命令和本机 `desktop-linux` 重跑 `b8hgqqhgx`。B3 `b0fduzyyf` 退出 0（7867 modules，28.18s），只代表本条之前的门户版本。继续核对 F/G/H：查询和映射追踪链接未指定只读页签，验证页的读/写回执也未区分，审计查询虽读取 `verification_run` 却未投影其中的拒绝或分支停止码。保留审计权限与过滤，不投影原始详情，只加入结构化 `reasonCode/stopCodes`。扩写范围：内核审计投影/测试，查询/映射/验证与审计页、浏览器断言及接口文档。先在 K 执行 `ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider tests/test_audit_evidence.py`（清继承环境），为脱敏投影留 RED。

- **2026-12-28 · P1-23/26 · RED · 当前会话** — 投影定向 B1 **4 failed**：已存的 `code/stopCodes` 未出现在审计 API 投影。正式浏览器 spec 已先补列表及一跳证据入口、失败和部分图谱精确定位、只读证据页签和原因码的断言；本会话不绕过 B4 的权限限制，E2E 尚无运行证据。下步只投影两组服务端结构化码，保留业务动作/只读证据跳转及其既有权限，再复跑 B1、B3；B2 首批输入不改。

- **2026-12-28 · P1-23/26 · SAVE · 当前会话** — 查询浏览分开保存列表/详情/展开追踪号，一跳可查看路径审计及截断；列表使用最后一页本身的渠道/集合/时点。只读链接进入证据页签，验证 Action 的成功回执进入业务动作。审计页及接口契约新增结构化停止原因，不返回日志原文。接着 K 清继承环境运行 `ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider`；门户 checkout 绝对路径运行 `export PATH="$(cygpath -u "$LOCALAPPDATA")/ontocore-pnpm11/node_modules/.bin:$PATH"; pnpm typecheck && pnpm --filter @vben/web-antd build:isolated`，随后 `git diff --check`。B4 断言已落盘，未启动。

- **2026-12-28 · P1-23/26/27 · GREEN/VERIFY · 当前会话** — `b8hgqqhgx` 用本机 Desktop Engine `29.10.1`，**6 passed / 10 deselected**（381.88s），覆盖 API/SQL 反向两跳、本次拒绝、运行预览及 REST/MCP 终态追踪。新增投影目标后 B1 **144 passed / 132 skipped**（2.80s），投影四项由红转绿。新增普通运行读者用返回的追踪号读回拒绝、未命中和 F1 局部图失败原因的集成断言。B3 `bgghmxvl1` 进行中。下一条 K 清继承环境：`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_authorized_reads.py tests/integration/test_exchange.py tests/integration/test_bindings.py tests/integration/test_release_sets.py tests/integration/test_mappings.py tests/integration/test_confirmed_actions.py -k 'sample_fault or employee_graph_keeps or table_and_text or keeps_last_complete or drift_repair_undo or restore_preview_confirm_and_undo or second_member_upload_failure or mapping_inventory_preview or confirmed_sample_writes'`。此轮只跑测试，与 B3 写入不冲突；不是全量或正式浏览器验收。

- **2026-12-28 · P1-23/26/27 · VERIFY · 当前会话** — 差量后 B3 `bgghmxvl1` 退出 0，typecheck + 7867 modules，21.29s。最新 A–H/F1 定向 B2 为 `bvzwa3laf`，尚无最终结果。接着从仓库根跑 `git diff --check`、门户目录内 `node --experimental-strip-types --test apps/web-antd/tests/*.test.mts`、原型目录 `node --test --experimental-test-coverage tests/*.test.cjs`。检查正式浏览器断言可用 `pnpm --filter @vben/web-antd test:browser --list` 仅发现用例，不启动应用或浏览器，不将发现结果计为 B4 验收。

- **2026-12-28 · P1-25/27 · CLAIM/CONTRACT · 当前会话** — 门户单测 **8 passed**；原型逻辑 **47 passed**（其模块行覆盖 94.30%，不代表内核或门户）；`git diff --check` 退出 0，有行尾警告；Playwright 仅发现 **16** 项，未执行。G 对照发现文本候选依据直接采用生成器给出的 `quote`，未从输入验证；文本候选扩展字段也可携带本应只由目录产生的绑定方案。补真实原文区间与来源分类：Unicode 字符索引 `[start,end)` 内截取原文，不信生成器回传的引用文字；无有效区间明确标为无依据；文本候选不带物理绑定元数据。既有表绑定不改，真实模型仍未接。写入范围 `app/exchange.py`、独立候选单测和 AI 审阅说明、P1 契约；先写并运行 `ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider tests/test_candidate_sources.py`，验后再复跑混合材料的隔离用例。B2 `bvzwa3laf` 仍在验前一冻结点，本条不改变它的结果口径。

- **2026-12-28 · P1-25 · RED · 当前会话** — `tests/test_candidate_sources.py` **8 failed**：有效区间仍回传生成器概述，无边界和来源标识，未从输入生成有限片段。确认只留最多 240 个 Unicode 字符的实际区间，越界/无位置不冒充原文；目录候选继续只给已登记表列定位。新旧 `sourceSpan` 兼容，旧无分类字样时可按已有 `tableId` 区分。接着实现后复跑定向 B1 和 `test_exchange.py -k 'mixed_materials or table_and_text'`，后者需本机隔离 Docker。

- **2026-12-28 · P1-25 · A 走查 CONTRACT · 当前会话** — 找到 A 的实际缺口：`ws_order_instance` 仍把 `short_description`/`assignment_to` 硬映射为旧 `shortDescription`/`assignmentTo`，`reporter_by` 没有语义映射；会生成平行属性，已存在的稳定键得不到物理绑定。先补 PostgreSQL 集成断言，挑选已登记的稳定语义名（接口代码名与原型语义名两套别名），优先复用已有 ID；识别 `type` 为源判别列，不把疑似改名 `assignment_user_id` 自动写成修复。也测同批物理表与文本入稿，正文不自带绑定或切渠。K 清继承环境后先 RED `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_exchange.py -k mixed_materials`。当前 B2 已开始且用例预先收集，追加独立用例不改变前一任务证据范围。

- **2026-12-28 · P1-25/27 · RED/GREEN · 当前会话** — 混合材料 RED `byjgy5yip` **1 failed / 15 deselected**（20.51s），`short_description/assignment_to/reporter_by` 的候选 `elementId` 都是空，未复用已登记的三个属性 ID。上一个冻结点 B2 `bvzwa3laf` **10 passed / 45 deselected**（443.21s），已验目录失败与修复撤销、发布重试、映射预览、过往 AI 测试、恢复、样例动作、终态与 F1 审计，但其原 A/E/G 测试并未覆盖成功混合入稿或既有属性 ID。只读评审建议补浏览器用例从原始响应比对追踪号，并记录两类尚未落审计的回执（相似检索的精确路由提示、动作幂等重放）；不假造审计记录。现在修混合来源和语义映射，随后复跑最新证据。

- **2026-12-28 · P1-25 · SAVE · 当前会话** — 物理表候选已按领域字段别名匹配现有属性，保留属性本身的类型/标签；疑似改名及故障类型判别不当作实例语义属性。文本依据改为校验后的原片段，丢弃文本输出绑定方案，目录依据标为表列。下一条 K 清继承环境运行 B1 `ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider`、B2 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_exchange.py -k 'mixed_materials or table_and_text or register_export_import'`。继续同步门户候选来源和契约；不改生产连接。

- **2026-12-28 · P1-25/26 · GREEN/CLAIM · 当前会话** — 候选最新 B1 **152 passed / 133 skipped**，B2 `bmiuq0p9o` **3 passed / 13 deselected**（51.00s）：稳定属性同批目录/文本，文本无绑定，预览不写、确认不改路由；服务目录及文本兼容。门户候选目录列/实际原文/历史摘要已分开，B4 断言加了来源与绑定；审计浏览器断言改从来源请求取追踪号。再核 H：`previewAction()` 错从顶层读取 token（API 返回 `data.confirmToken`），生产门户点击确认实际不会发请求；且迟到响应可越过能力切换清空。保留服务端 L1 校验，门户解析已成功的嵌套回执、只在内存保留凭据、切换或编辑即失效、固定预览请求字段与集合、提交不自动重发。另为样例动作审计回执返回可验证的 `meta.auditTraceId`；幂等重放复用原审计追踪，未记录的拒绝或检索提示不提供跳转。写入限 `verify.vue` 与动作回执解析测试、内核动作/集成断言与接口契约。不改确认规则、重试或凭据存储结构。RED 执行门户目录 `node --experimental-strip-types --test apps/web-antd/tests/verification-action.test.mts`，内核目录清继承环境后 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_confirmed_actions.py -k confirmed_sample_writes`。

- **2026-12-28 · P1-26 · RED · 当前会话** — 前端新契约测试在新增解析器前加载失败 (`ERR_MODULE_NOT_FOUND`)，不是行为断言通过；内核 Docker 断言先验证已持久化动作回执不同于无记录请求，任务 `bbg2pv80s`。补核 H 的入口：若登录人无默认运维场景，原页面没有目录、无法选择已授权场景；仅在指定场景不存在或无权时请服务端返回默认可见目录，不修改权限。重放审计查原主体与幂等请求相关的提交记录；审计页仍要求工程师或评审角色。

- **2026-12-28 · P1-26 · RED/SAVE · 当前会话** — 隔离 Docker `bbg2pv80s` **1 failed / 1 deselected**（61.42s），成功预览缺少 `meta.auditTraceId`。已写入：成功预览和已落库提交回传审计号，重放按原主体、原集合、场景与请求条件只查原提交；拒绝/等待若未落审计则无号。门户按 `data.confirmToken` 和已请求范围接受确认，编辑/切换作废，确认只发送捕获的请求体，结果与凭据分离。现在在 K 清继承 `ONTOCORE_*` 后 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_confirmed_actions.py`；在门户运行 `node --experimental-strip-types --test apps/web-antd/tests/*.test.mts`。不改变原权限或打开现场连接。

- **2026-12-28 · P1-26 · SAVE · 当前会话** — 门户单测 **12 passed**。隔离 B2 `bwc3s8n7z` **1 passed / 1 failed**（85.88s）：新回执已定位到两条原提交记录，测试误把审计 `userId` 写成登录名。断言改取可信 `/auth/me.userId`，并覆盖超时、限频、切换后重放原集合与追踪；同一 B2 命令复跑。不改主体 ID 契约。新增隔离浏览器断言：迟到预览失效、当前预览显式确认、请求的集合和参数不变、动作审计定位；尚未运行 B4。

- **2026-12-28 · P1-26/27 · GREEN/VERIFY · 当前会话** — 修正夹具断言后，隔离动作 B2 `bzfvjr7wd` **2 passed**（78.16s，有现有 Starlette 弃用警告），成功/未知/限频及换版重放的审计回执、无重复业务写、审计访问保护均通过。已同步 §5 业务动作与 §7 混合候选契约。现执行 B1；B3 在门户 PATH 前置本机 pnpm 11（见 [B3](#checks)），运行 `pnpm typecheck && pnpm --filter @vben/web-antd build:isolated`，另 `pnpm --filter @vben/web-antd test:browser --list` 仅确认发现用例；从仓库根 `git diff --check`。正式浏览器运行门禁仍独立开放，历史 `[x]` 不代表最新冻结点。

- **2026-12-28 · P1-26/27 · VERIFY · 当前会话** — B1 **152 passed / 133 skipped**，3.31s；仓库 `git diff --check` 退出 0（有 CRLF/LF 警告），浏览器发现 **17** 项。B3 `bn6ihtuxy` 退出 2，`verify.vue` 的动作参数条件表达式将未使用字段推断为可选 `undefined`；改为各分支按 `Record<string,string>` 返回，不改请求字段。复跑同一 B3 命令。

- **2026-12-28 · P1-23/27 · CLAIM/CONTRACT · 当前会话** — 继续 F 点击流：`openRelated` 在目标接口完成前改变左侧对象类型，且等待整个请求都屏蔽选择监听；后来手选的类型可能显示旧请求返回的字段。图谱点击又走另一套逻辑。限定改动 `P/src/views/service/query.vue` 与业务组件测试；以实际 Vue 挂载加内存假 API 重现，不启用浏览器/真实服务，不用浏览器用例发现替代执行。关联和图谱点击共用同一精确查询：待目标确认前保留原选中/字段；成功同时切换类型、业务键和回执，失败保留原视图和失败回执，手动换对象使旧请求失效。API 和只读授权不变。

- **2026-12-28 · P1-23 · RED · 当前会话** — 在门户根执行 `node --input-type=module -e 'import { startVitest } from "vitest/node"; await startVitest("test", ["runtime-query-view.spec.ts"], {run: true}, {envDir: false});'`，退出 1，**2 failed / 1 passed**。挂载实际查询组件：关联请求未返回时输入已经换成 `10002`；空结果还原对象后，选择监听清掉了原工单和失败证据。保留同一组断言做 GREEN；使用内存响应，不读取 dotenv、不启动浏览器。

- **2026-12-28 · P1-23/27 · GREEN/VERIFY · 当前会话** — F 挂载测试同一命令 **3 passed**：原工单留到关联成功，未命中保留原工单和失败审计号，列表和图谱接续同一目标精确读，手选对象后忽略迟到回复。更改只在门户查询与回归；H 最新 B3 `b2y6vzosu` 退出 0（7868 modules），仅覆盖 F 这次修复前冻结点。现在启动完整 B2（预计可能超过 30 分钟）：K 清继承 `ONTOCORE_*`，运行 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short`；仅本机 Docker PG/MinIO，预期全部适用用例通过，未出结果前以定向证据为准。F 最新 B3 按 §3 复跑。

- **2026-12-28 · 门户交互统一优化 · CLAIM · 当前会话** — 基线 `main@4c7d656`。保留全部未提交实现。用户要求统一优化当前正式页面交互。写入范围：门户九入口页面、共用交互样式、既有挂载测试与本台账；不改内核接口、授权、发布契约，不搬原型代码，不接现场。预期：选中对象/版本可辨、查询点行后右侧检视、空态和加载可见、审计回车可查、映射筛选可点选。证据：未跑。下一条：先改共用样式与查询/映射/审计，再改其余页面。

- **2026-12-28 · 门户交互统一优化 · SAVE · 当前会话** — 已落盘共用 `portal-page.css`，并改查询/映射/审计/概览/AI/版本/验证/模型/画布/样例/登录的选中态、空态、加载和操作反馈。查询检视改到右侧，映射渠道可点选，审计支持回车与行详情。e2e 既有按钮文案未改。证据：未跑。下一条：门户根目录跑 Node 单测与查询/验证挂载测试。

- **2026-12-28 · 门户交互统一优化 · GREEN · 当前会话** — `apps/portal-web`：`node --experimental-strip-types --test apps/web-antd/tests/*.test.mts` 退出 0，**12 passed**。同一目录 `vitest` 查询/验证挂载 **5 passed**。下一条：PATH 前置 pnpm 11 后 `pnpm typecheck && pnpm --filter @vben/web-antd build:isolated`。

- **2026-12-28 · 门户交互统一优化 · RED · 当前会话** — B3 typecheck 退出 2：`audit.vue` 自定义行回调把 `selectedId` 当成 Ref，且可能为 null。改为显式 `selectRow` 与空值比较，不改审计接口。下一条：复跑同一 B3 命令。

- **2026-12-28 · 门户交互统一优化 · GREEN · 当前会话** — B3：pnpm 11.16.0 `typecheck && pnpm --filter @vben/web-antd build:isolated` 退出 0，**7869 modules**。Docker Desktop `29.10.1`，5177/8787 空闲。即将跑 B4 Chrome：`tests/integration/studio_browser.py`。长命令先记录再跑。

- **2026-12-28 · 门户交互统一优化 · RED · 当前会话** — B4 Chrome 退出 1，Playwright **14 passed / 3 failed**。查询页「正在读取运行对象…」与标题「运行对象」子串冲突；验证页在目录未就绪时点击快捷查询，结果被集合监视清掉；模型动作页在加载完成前显示未登记。下一条：改加载文案、目录就绪后再允许验证查询、模型加载完成后再读对象定义，然后复跑 typecheck 与 B4。

- **2026-12-28 · 门户交互统一优化 · GREEN · 当前会话** — typecheck 退出 0；查询/验证挂载 **5 passed**。即将在 5177/8787 离开 Listen 后复跑 B4 Chrome。

- **2026-12-28 · 门户交互统一优化 · RED · 当前会话** — B4 Chrome 复跑退出 1，Playwright **11 passed / 6 failed**。模型把 `studio.loading` 并进定位监视后反复重载；对象调用误用按名字排序后的第一个场景 `itsm-follow-up`；样例拒绝文案缺空格，与既有 e2e 句子不一致。下一条：加载完成只重读对象定义、按目录挑选可调用场景、拒绝文案补空格，再复跑 typecheck 与 B4。

- **2026-12-28 11:36 +08 · 门户交互统一优化 · GREEN · 当前会话** — 模型页加载完成后只重读对象定义；调用按 `mcp/catalog` 挑选包含该能力的场景，目录读取失败则继续下一项；样例抽屉优先 `inquire` 场景。查询目录加载与搜索序号分开。拒绝文案为「模拟业务 API 拒绝」。本轮门户 `pnpm --filter @vben/web-antd typecheck` 退出 0；查询/验证挂载 **5 passed**。5177/8787 无 Listen，Docker `29.10.1`。即将跑 B4 Chrome。长命令先记录再跑。

- **2026-12-28 · 门户交互统一优化 · RED · 当前会话** — B4 Chrome 退出 1，Playwright **14 passed / 3 failed**。映射从对象数据来源返回后 5 秒内仍显示「尚未激活 · 对象 0」；验证页缺码停后审计关键字是缺码图谱追踪，测试却拿到了另一条 `instance-graph` 响应；查询页返回后同时命中审计页「查询」。原因包括九入口未开 keepAlive、审计按完整路径拆标签、映射串行读取。下一条：补页签缓存与查询同步、映射并行读取、缺码停按请求体等待对应图谱，再复跑 typecheck 与 B4。

- **2026-12-28 11:48 +08 · 门户交互统一优化 · GREEN · 当前会话** — 九入口 `keepAlive`，审计/验证/AI/版本 `fullPathKey: false`。映射并行读取并在回访时刷新；查询目录未就绪时禁用查询；验证页跟随路由查询；审计主按钮改为「检索」。缺码停等待 `GZ00000087` 的图谱响应。typecheck 退出 0；查询/验证挂载 **5 passed**。即将复跑 B4 Chrome。长命令先记录再跑。

- **2026-12-28 · 门户交互统一优化 · VERIFY · 当前会话** — 本轮证据：门户 `node --experimental-strip-types --test apps/web-antd/tests/*.test.mts` 退出 0，**12 passed**；查询/验证挂载 **5 passed**；`pnpm --filter @vben/web-antd typecheck` 退出 0；`build:isolated` 退出 0，**7869 modules**。B4 Chrome：`PLAYWRIGHT_CHANNEL=chrome ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider -s tests/integration/studio_browser.py` 退出 0，Playwright **17 passed**（4.2m）。九入口选中态、空态、加载、页签回访和审计跳转已有浏览器断言。未提交。P1-27 冷接手仍开放。P1-14 未授权。下一条：另一执行者按本页做冷接手。

- **2026-12-28 12:25 +08 · 技术选型评审稿 · CLAIM · 当前会话** — 基线 `main@e56536a`，工作树干净。用户要求按当前平台实际用到的技术生成评审用技术选型文档。写入范围：`docs/02-architecture/技术选型.md`、README 与概要设计入口、本台账。不改 `apps/`，不接现场。证据：未跑。下一条：对照 `pyproject.toml`、门户 catalog、迁移与适配器后落盘评审稿。

- **2026-12-28 · 技术选型评审稿 · VERIFY · 当前会话** — 已落盘 `docs/02-architecture/技术选型.md`，并在 README、概要设计第 6 节和工程 README 加入口。文档按依赖清单、迁移、编译器、适配器和 ADR 区分已实现、样例与设计预留；写明 owlready2 / pySHACL 未列入现行依赖。未跑产品测试，因为本批只改文档。未提交。下一条：按该稿第 10 节组织评审。

- **2026-12-28 · H 催办前置 / P1-26 · CLAIM/CONTRACT · 当前执行者** — 核对 `main@e56536a`（与本机 `origin/main` 记录相同），保留技术选型与其文档入口、台账和 Word 临时文件；`apps/` 起点无未提交改动。最新已有门户交互版 Chrome **17 passed**（上方记录）；较早的全量 B2 `byujo19en` 因系统内存压力被中止，未得结论，不自动重启。逐项走查确认 H 实际缺口：催办只查存在/主体范围，关单和未知状态仍可能预览/确认；需要将附录登记状态映射、确认时复验和失败追踪落到样例。写入范围 `app/runtime/actions.py`、样例动作适配器和 `tests/integration/test_confirmed_actions.py`、审计原因展示与契约。仅本机合成故障单：不可催状态不给凭据；确认后状态不再允许，返回 `stale_precondition`、作废该确认，不发生写入、不占后续新请求的催办间隔。保持 REST/MCP 同引擎、原权限和 P1-14 不接现场。先写 RED，再从 K 清继承 `ONTOCORE_*` 后执行 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_confirmed_actions.py -k urge_requires_current_status`，不启动全量回归。

- **2026-12-28 · H 催办前置 · RED · 当前执行者** — 隔离 `bg0t44wcc` 退出 1，**1 failed / 2 deselected**（61.09s），已关闭样例 `GZ00000021` 仍回 `preview_ok` 而非 `rejected`。测试同组还断言未知状态、确认前关单、审计、重复请求以及不占催办间隔。只核事实允许性，已知 `open/pending` 才继续；样例已登记中文标签和原码若冲突也按未知处理。先落最小实现，再用原选择器复跑。

- **2026-12-28 · H 催办前置 · SAVE · 当前执行者** — 样例适配器按登记状态判断是否可催，正式动作预览拒绝关闭/未知、提交校验原确认后在限频与写适配器前重读；失效确认留下持久 `stale_precondition` 和可安全投影的原因码，不消耗催办间隔。无迁移、外接或授权变化。用前一条同一隔离 RED 命令转 GREEN；门户仅补针对本拒绝的说明与审计列，不加菜单。

- **2026-12-28 · H 催办前置 · GREEN · 当前执行者** — K 清除继承 `ONTOCORE_*` 后，`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_confirmed_actions.py` 隔离任务 `bfnwp9mxq` 退出 0，**3 passed**（160.10s，1 条既有 TestClient 弃用警告）。含关单/未知拒绝、确认前变化、重复回放及新请求不被误限频。门户两条拒绝文案断言 RED，加入说明后在 `apps/portal-web` 用 `node --input-type=module -e 'import { startVitest } from "vitest/node"; await startVitest("test", ["runtime-query-view.spec.ts", "runtime-verify-view.spec.ts"], {run: true}, {envDir: false});'` 退出 0，**7 passed**。无现场连接、提交或迁移。下一条：补契约与浏览器真实拒绝回执。

- **2026-12-28 · H 审计定位 / P1-26 · CLAIM/CONTRACT · 当前执行者** — 同一 `main@e56536a` 围绕动作拒绝证据核验，保留上方工作树。`audit.vue` 将三个审计接口套用同一结果值，且复用页可能携带不相容结果筛选，令链接里的有效追踪号无记录。只改 `P/src/views/gov/audit.vue`、挂载/浏览器测试和接口文档。不扩大读取权限或更改筛选接口。结果按各接口实际字段枚举；切换类别或打开新的追踪/版本定位清除旧结果，不让旧请求回写。先在 `apps/portal-web` 用 `node --input-type=module -e 'import { startVitest } from "vitest/node"; await startVitest("test", ["runtime-audit-view.spec.ts"], {run: true}, {envDir: false});'` 复现两类缺口，再完成 B3/B4。全量 B2 不重启。

- **2026-12-28 · H 审计定位 · RED · 当前执行者** — 按上一条 Vitest 命令退出 1，**2 failed**：动作结果选项是 `ok/rejected/failed`，缺 `executed` 等值；来自业务验证的精确 `traceId` 跨页打开时仍提交旧 `outcome=rejected`。下一条：在 AuditView 统一应用新定位、分类型筛选，复跑挂载断言。

- **2026-12-28 · H 审计定位 · GREEN/SAVE · 当前执行者** — 业务动作、治理变更、只读证据各用实际结果值；切类别和打开审计链接清除旧结果，仍用原 API 和权限。`apps/portal-web` 运行 `node --input-type=module -e 'import { startVitest } from "vitest/node"; await startVitest("test", ["runtime-audit-view.spec.ts", "runtime-query-view.spec.ts", "runtime-verify-view.spec.ts"], {run: true}, {envDir: false});'` 退出 0，**9 passed**；`node --experimental-strip-types --experimental-test-coverage --test apps/web-antd/tests/*.test.mts` 退出 0，**12 passed**，仅加载的四个 helper 行覆盖 100%、分支 90.43%。B1 按 §3 退出 0，**152 passed / 134 skipped**。P1 接口契约 §5/§9 已同步；`studio-p104.spec.ts` 新增关单预览、无确认和审计定位断言，尚未跑。下一条：本机按 §3 先跑 B3（`pnpm typecheck && pnpm --filter @vben/web-antd build:isolated`），成功后确认 8787/5177 空闲并跑 B4 Chrome（`PLAYWRIGHT_CHANNEL=chrome ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider -s tests/integration/studio_browser.py`），不与其他重型隔离任务并跑。全量 B2 不重启。

- **2026-12-28 · H 审计定位 · RED · 当前执行者** — B3 任务 `bxlit3vid` typecheck 退出 2，`audit.vue` 的选择回调参数窄于 Ant Design Vue `SelectValue`，因此未进入打包。为输入边界收窄类型后复跑 B3，成功才跑 B4。另 B5 `node --test --experimental-test-coverage --test-reporter=dot tests/*.test.cjs` 退出 0，47 个通过标记；`git diff --check` 退出 0，仅换行提示。内核 coverage 未安装，不报整体覆盖率。

- **2026-12-28 · H 审计定位 · SAVE · 当前执行者** — 把 Select 回调的外部参数收窄为字符串，三份挂载回归复跑 **9 passed**。按前述 B3 → 端口空闲检查 → B4 Chrome 顺序启动任务 `bp4ohnm8t`，不并跑重型测试；尚未收到结果。补同步《API 错误码与补充端点》。独立回收站没有列入四组九入口的评审范围，保留现有草稿删除与撤销，不据之前的接手栏增设菜单。继续保留技术选型文档及他人文件。

- **2026-12-28 14:52 +08 · P1-27 复跑入口 · SAVE · 当前执行者** — 在 §3 增加 A–H/F1 的正式断言索引，便于接手者按任务小批复跑。原型目录按 B5 标准命令 `node --test --experimental-test-coverage tests/*.test.cjs` 退出 0，**47 passed**，所加载模块行 94.30%、分支 87.12%、函数 97.40%；不是整个平台覆盖率。`git diff --check` 退出 0，仅行尾转换提示。B3/B4 仍待任务结果；已请求一次只读差量评审，未开启多执行者写入。

- **2026-12-28 14:53 +08 · H 差量评审 · CLAIM/CONTRACT · 当前执行者** — 只读评审发现两条缺口：确认前原单已不存在，原有授权检查先返回 `not_found`，未消费凭据或留终态；修改验证页单号后，旧拒绝说明没有标识原单。仍为 `main@e56536a` 同一切片。确认提交中，先验证能力、主体与原凭据，再核对已绑定原单的存在/状态，只有有效确认才持久化 `stale_precondition`；原角色及非本人工单拒绝不放宽。门户保留审计回执，但拒绝说明显示请求中保存的原单号。先补挂载 RED，并在 B4 结束后在 K 清继承 `ONTOCORE_*`，用 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_confirmed_actions.py -k 'urge_requires_current_status and missing'` 验证后端 RED，不与 B4 重叠启动容器。

- **2026-12-28 · H 差量评审 · RED · 当前执行者** — `apps/portal-web` 下 `node --input-type=module -e 'import { startVitest } from "vitest/node"; await startVitest("test", ["runtime-verify-view.spec.ts"], {run: true}, {envDir: false});'` 退出 1，**2 failed / 2 passed**。原单拒绝后改填另一单，旧说明仍显示且没有原单号；测试同时要求原审计记录仍可定位。后端缺单转终态测试已保存，等既有浏览器任务退出后单跑 RED。

- **2026-12-28 · H 差量评审 · GREEN/RED · 当前执行者** — 门户按已发请求保留原单号和历史审计链接，三页挂载 **9 passed**。前一版 `bp4ohnm8t` 的 B3 typecheck/build 成功（7869 modules）；B4 Chrome **17 passed / 1 failed**（pytest 退出 1），新增关单拒绝及真实审计通过。失败是既有「对象检视器可预览语义修改并在动作页只读调用」，5 秒断言超时时 Playwright 快照仍显示「正在读取对象定义…」。保留原函数与只读结果断言，先等实际加载状态结束，不设固定睡眠。后端缺单 RED 任务 `b3ew6gjut` 已在 B4 退出后按上条命令启动。后续 B3/B4 用新增边界修复后的工作树复跑，不将前一版 17/1 记作通过。

- **2026-12-28 · H 缺单使确认失效 · RED · 当前执行者** — `b3ew6gjut` 退出 1，**1 failed / 3 deselected**（63.08s）。原单消失后确认实际返回 `not_found` 而非终态 `stale_precondition`，断言符合预期 RED。接下来将样例原单范围与实时事实复验放在有效凭据之后；未发布/角色检查不动，原单授权失败仍闭合。复跑整份 `test_confirmed_actions.py`，再按 §3 串行跑 B1/B3/B4。

- **2026-12-28 · H 缺单使确认失效 · SAVE · 当前执行者** — 催办原单核对合并到单次样例读取，预览仍阻断缺单/非本人，提交凭据通过后复验；不能催或已消失时以原键持久化失败、无新写。API 契约明确缺单。浏览器用例保留真实接口和结果断言，补等实际加载结束。即将按原 K 隔离命令 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_confirmed_actions.py` 复跑动作组；再按 §3 复跑 B1、B3、B4，不启动全量 B2。代码已保存、结果未跑。

- **2026-12-28 · H 缺单使确认失效 · VERIFY/PAUSE · 当前执行者** — K 清除继承 `ONTOCORE_*` 后，`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_confirmed_actions.py`（`by3q8z9mr`）退出 0，**4 passed**（195.17s，既有 TestClient 弃用警告）。关单与原单消失两组均作废原确认、无业务写，同键重放保留原拒绝；挂载 **9 passed**，B1 最新 **152 passed / 135 skipped**；带 pnpm 11 的 `apps/portal-web` 执行 `pnpm typecheck` 退出 0。`git diff --check` 退出 0，仅换行提示。已向用户直接回复进度；未启动新容器。前一版 B4 **17 passed / 1 failed**，不算全绿。接手仍从 §3 的 `pnpm --filter @vben/web-antd build:isolated` 与 B4 Chrome 串行复跑，随后安排 P1-27 冷接手；不自动重启内存中断的全量 B2，不接 P1-14 现场。未提交。

- **2026-12-28 · P1-27 本地验收收口 · CLAIM · 当前执行者** — 用户最新明确「请将这个任务完成」。继续 `main@e56536a` 当前工作树，保留技术选型等既有文件，不改权限、不接现场。用户本次明确要求完成，允许复跑先前因资源压力中止的完整 B2。先串行 B3 和 B4 Chrome；随后由未参与本切片的接手者只读本页，核对 HEAD/脏文件，复跑 B1 并记录定位用时。再完成 B2 全量与必要复测，关闭本地验收则如实保留 P1-14。写入范围：本台账及确有失败时的目标修复。按 §3 执行 `pnpm --filter @vben/web-antd build:isolated`，再执行 `PLAYWRIGHT_CHANNEL=chrome ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider -s tests/integration/studio_browser.py`，不与其他重型测试并行。

- **2026-12-28 · P1-27 本地验收 · SAVE · 当前执行者** — B3+B4 已串行启动，任务 `bp93gw2tx`。正式门户源码在此长任务内冻结；只补契约中预览拒绝 `auditTraceId` 的旧描述，避免与实际后端不符。验收期间本机 Docker Engine 可用内存约 7.65GiB，后续完整 B2 不与 Chrome 重叠。完成后新接手者仅读台账复跑 B1，并按 §3 的 A–H 索引留定位用时。

- **2026-12-28 · P1-27 本地验收 · GREEN · 当前执行者** — `bp93gw2tx` 顺序执行 B3+B4 退出 0。typecheck 与 `build:isolated` 成功，**7869 modules**，构建 18.44s；正式门户 Chrome Playwright **18 passed**（4.5m），pytest **1 passed**（327.74s），涵盖新增关单拒绝/审计与既有对象检视器加载修复。不是现场证据。下一步按用户完成要求串行启动 B2 全量；新接手者从本页只读复现 B1，记录定位时间。

- **2026-12-28 15:19 +08 · P1-27 冷接手 · GREEN · 未参与本切片的接手者，主执行者代记** — 接手者仅读本页，核对 `main@e56536a`（B1 前后未移动）、14 个已修改和 3 个未跟踪项，未读取 `.env`、未改文件。实际 `(cd apps/ontology-kernel && for name in ${!ONTOCORE_@}; do unset "$name"; done && ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider)` 退出 0，**152 passed / 135 skipped / 0 failed**，pytest 4.77s，外壳计时 7s。约 1 分钟定位并复现 B1；§3 的 A–H/F1 定向入口全部找到。未启动第二套 Docker，不影响全量 B2。证据只支持本机冷接手，不替代现场。

- **2026-12-28 · P1-22/24/25 浏览器路径补验 · CLAIM · 当前执行者** — 复核已勾退出与 B4 实际断言：仅「看到」发布按钮，未实际点击两阶段发布/激活失败/恢复；映射未从对象完成绑定确认，AI 表建对象未验证取消/整批撤销。用户要求完成，不能把这些旧保留项当已覆盖。写入范围 `P/e2e/studio-p104.spec.ts`、K 的 `studio_browser.py` 隔离夹具及确实失败的目标修复，不新增生产端点。故障只注入隔离 MinIO 包装 store，验证上线失败保留指针，随后正常恢复、撤销。全量 B2 `bte51hifr` 结果先收集；新版本 B4 冻结后串行跑。

- **2026-12-29 · P1 九入口复走读 / P1-27 · CLAIM · 本轮执行者** — 接续 `gyx-ontology/main@e56536a` 当前工作树，保留上轮催办、审计、技术选型和客户交付改动；不切分支、不提交、不接现场。前轮全量 B2 退出 1：285 通过、2 失败，均为反向 `reportedBy` 多出合成工单 `GZ27444916`。先复跑 B1 与定向反向查询，核查合成写入夹具隔离；同时按九入口和 A–H/F1 对照当前生产代码，并补待验的正式浏览器链。允许写入已确认缺口、其定向测试及本台账；开源目录只读。下一条从 K 清继承 `ONTOCORE_*` 后运行 `ONTOCORE_RUN_PG_TESTS=0 py -3.12 -m pytest -q -p no:cacheprovider`。Docker 本机管道当前不可用，先尝试启动本机 Desktop，再验证隔离 B2/B4。

- **2026-12-29 · P1-27 样例回归 · CONTRACT · 本轮执行者** — B1 `152 passed / 135 skipped`，退出 0（2.44s）。本机 `desktop-linux` 已启动，Engine `29.10.1`。`sample_writer.create_incident` 写入进程共享样例目录，而动作集成夹具仅清空写流水和催办次数；先按全量顺序执行本人建单测试随后两个反向查询断言，验证测试污染，不放宽生产过滤。命令：K 清继承 `ONTOCORE_*`，`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_confirmed_actions.py::test_confirmed_sample_writes tests/test_reverse_graph_reads.py -k 'confirmed_sample_writes or scoped_business_api or reporter_sql_intersects'`。

- **2026-12-29 · P1-27 / P1-25 · RED / CONTRACT · 本轮执行者** — 顺序复现任务 `bbnrim77w` 退出 1，3 通过、2 失败，两个反向读都读到上一个用例刚创建的同一合成单。按单测试替换 Incident 目录和写状态，结束归还；生产读取不改。AI 走读确认正式文本入口固定返回「建模网关尚未配置」，且现有入稿仅处理对象/属性。补原型结构化文本的本地规则链（对象、属性、关系；复用 Core 引用、不连接模型、不执行文本），再补版本确认与 A/E/H 浏览器验收。接口不增权限，使用现有草稿事务。先写独立服务端文本入口回归和版本页点击 RED，再实现。

- **2026-12-29 · P1-27 / P1-21 / P1-25 · GREEN / RED · 本轮执行者** — 合并定向 `b2628s3x8` 退出 1：建单及反向查询 5 项通过，新的本地文本测试因默认网关返回 503 而失败，16 项未选；未记为整体通过。版本页定向 Vitest 两个 RED 确认打开操作即发请求；接入确认弹窗后两项通过（取消不写，确认切换携带预期指针）。下一项：完成文本候选依赖与普通草稿变更预演，复跑交换回归；正式门户浏览器及本轮完整 B2 尚未通过验收。

- **2026-12-29 · P1-25/24/21 · GREEN/SAVE · 本轮执行者** — `bik8n2ceb` 交换集成 17 项通过（250.91s）；映射分类和继承覆盖定向由 2 项失败转为 3 项通过（42.85s）。后续只读审查复现候选隐式主键/冲突、映射可见范围、清除路由后删除对象再撤销共 5 项失败，已改相应边界，尚待复跑。门户已接本地文件示例、候选撤销、跨包关系定位和继承覆盖；隔离构建退出 0。准备复跑 B1、门户挂载及 B4 Chrome；不与完整 B2 并跑，不接现场。

- **2026-12-30 · P1-27 本地验收 · CLAIM/RED · 本轮执行者** — 核对 `gyx-ontology/main@e56536a`，保留现有脏文件。上次 B1 155 通过、140 跳过，B3 合格，门户挂载 12 通过、Node helper 12 通过，B5 47 通过。B4 `b63v6wefy` 退出 1，Chrome 19 通过、2 失败：画布节点文字拦截测试点在圆心的点击；版本流程超时，具体阶段待查错误快照。对象路由继承的浏览器断言已保存，尚未执行。本步只改确有问题的目标路径、相应测试/接口说明和台账。先检查两份浏览器证据和夹具，再跑映射/交换定向 B2 与修复后的 B4，重型任务串行。P1-14、现场数据和提交均不在授权范围。

- **2026-12-30 · P1-27 本地验收 · CONTRACT · 本轮执行者** — B4 快照证实版本用例停在校验：`browser-p1-review` 不满足数字三段标签，因此发布按钮保持禁用；当前用例已改为 `99.1.0`。画布点击实际 SVG 文字（与用户一致），不强制点击被遮挡的圆。Docker Desktop 本机引擎尚未启动，先用 `docker desktop start --timeout 90` 恢复；K 清继承 `ONTOCORE_*` 后定向 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_mappings.py tests/integration/test_exchange.py`，随后 B4。复核 A–H/F1：正式绑定编辑确认、SQL 漂移后门户保留组织分支仍需补验，不为模拟失败增设生产操作。

- **2026-12-30 · P1-24 · CONTRACT · 本轮执行者** — 对照映射「按当前草稿即时重算，不保留过期语句」，发现总表预览不会跟包、筛选、页签或回访刷新失效，旧行请求晚回还能覆盖新行预览。写入范围 `P/src/views/data/mapping.vue` 与挂载测试，不改权限或后端；预览绑定具体行与本次清单，刷新、切换离开或请求较新时忽略旧结果。另只读检查绑定/F1 浏览器夹具，不并行改文件。B2 定向任务 `bm5nw6jr2` 已开始，未出结果。

- **2026-12-30 · P1-24 · RED · 本轮执行者** — 门户根 `node --input-type=module -e 'import { startVitest } from "vitest/node"; await startVitest("test", ["mapping-view.spec.ts"], {run: true, envDir: false});'` 退出 1，2 项在行为断言失败：迟到故障单结果覆盖较新目录预览，切换到 Core 后故障单旧预览仍显示。接着添加请求新鲜度与销毁回访控制，复跑相同断言。

- **2026-12-30 · P1-24 · GREEN · 本轮执行者** — 总表的请求预览带上对象限定名，重新读取清单或离开页签时清空，迟到结果不会覆盖新请求。门户挂载 `bmr8kzwpe` **14 passed**（含新增映射 2 项），Node helper **12 passed**，退出 0。B3 类型检查/隔离构建 `beje3lt0t` 等结果；B4 尚未启动，本步不改模型权限。

- **2026-12-30 · P1-25 · RED · 本轮执行者** — Docker 已启动，定向 `bm5nw6jr2` **21 passed / 1 failed**（335.17s，退出 1）。失败 `test_partial_candidate_acceptance_keeps_dependents_reviewable`：先采纳表对象后隐式业务键（如 `ServiceCatalog.catalogId`）标签取稳定名，剩余目录主键候选用列注释，严格标签比较误阻断物理绑定。目录主键候选本意仅绑定已登记或同批隐式键，不能以目录标签替换定义；仅真实目录绑定且与对象实际主键吻合时跳过语义属性创建，文本继续校验类型与标签。保留部分采纳原断言并补确认后实际绑定，再复跑 B1 及交换定向。

- **2026-12-30 · P1-25 · SAVE · 本轮执行者** — 已将目录主键候选作为绑定操作，不让元数据列注释改变已有主键定义；选择真实业务主键外的属性仍走语义冲突检查。交换用例额外验证 `sys_id` 绑定到同一个 `catalogId`。下一条在 K 清继承 `ONTOCORE_*` 后执行 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/test_candidate_operations.py tests/integration/test_exchange.py -k 'candidate_operations or partial_candidate or catalog_table_and_text or mixed_materials or local_material'`；随后 B4，不并跑重型夹具。

- **2026-12-30 · P1-25/27 · GREEN · 本轮执行者** — `biaiosr88` 退出 0，主键保留、部分采纳及混合材料定向 **7 passed / 13 deselected**。本轮此前 B1 `b4vl9hy1r` **155 passed / 140 skipped**，B3 `beje3lt0t` 类型检查和隔离包通过（7869 modules, 20.68s）；两者仍需在最后一批改动后再验。B4 下一条：K 清继承 `ONTOCORE_*`，PATH 前置 pnpm 11，`PLAYWRIGHT_CHANNEL=chrome ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider -s tests/integration/studio_browser.py`；先验证当前保存的版本/画布/路由流程。另一小步仅写映射组件测试，浏览器运行期间不改前端实现或浏览器用例。

- **2026-12-30 · P1-24 · CONTRACT · 本轮执行者** — 跟进评审：同包切换渠道后，清单刷新失败会使上一筛选的表重新可操作；预览失败错误离开页签仍可见。目标是失败后不展示过期的对象或漂移清单、预览错误随预览上下文消失，刷新失败仍有提示。先补挂载 RED，不改后端。

- **2026-12-30 · P1-24 · RED · 本轮执行者** — `mapping-view.spec.ts` 2 过、2 失败：新渠道加载时仍画出旧 `Incident`，连接登记仍显示原预览错误。B4 `bgvzj3n6f` 已启动；不在其间编辑运行中的应用源码。另对照 F1 和证据契约，查询浏览 KeepAlive 返回未刷新目录，且改选择使迟到预览回执失效却残留 loading；业务验证读失败丢掉已有证据追踪号。独立添加挂载用例，修复范围仅前端。

- **2026-12-30 · P1-23/26/27 · RED/SAVE · 本轮执行者** — 查询和业务验证挂载合计 7 过、3 失败：KeepAlive 返回仍读到旧渠道/旧集合，切换对象后预览不能再次点，读失败只剩错误消息而无对应审计追踪。F1 独立浏览器用例已保存：真实 UI 绑定取消和确认、联合发布、S1 查询与关联、S2 漂移后的请求证据及健康员工组织分支。尚未接入隔离 runner 或执行，不把新用例视作通过。

- **2026-12-30 · P1-27 · RED · 本轮执行者** — B4 `bgvzj3n6f` 退出 1，**17 过、5 失败**。截图确认：覆盖操作已入稿但对象数据来源刷新未等到，未执行清除使后续校验缺 SQL 主键；结构导入的演示函数未给角色，也真实阻断发布。概览和刷新画布停在加载快照；Core Employee 节点本身有同文两行 `tspan`，应定位单一节点内首行再核对关系。先修挂载用例涉及的前端行为，再处理隔离浏览器断言与测试间草稿污染。最新 B1 **155 过 / 140 跳过**。

- **2026-12-30 · P1-23/24/26 · GREEN · 本轮执行者** — 映射刷新时不保留旧行及旧漂移，预览错误跟随上下文；查询回访重检运行集合，版本不同才清旧结果，切换对象解除过期预览 loading；业务验证失败保留服务端只读证据追踪号。门户挂载 **19 过**、Node helper **12 过**。F1 新增独立 fixture，下一条在 K 清继承环境、前置 pnpm 11：`PLAYWRIGHT_CHANNEL=chrome ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider -s 'tests/integration/studio_browser.py::test_studio_browser[f1]'`，先跑可单独重现的 F1，其他测试改动仅限 `studio-p104.spec.ts`（先不改运行中的源码）。

- **2026-12-30 · P1-20/27 · RED · 本轮执行者** — F1 `bau94emns` 尚未进入绑定，按钮实际为 `草 稿`（Ant 两字间空格），已改正则并给控件较短操作超时。映射漂移挂载新增 RED（4 过 / 1 失败）：后端目录提供物理表、疑似新列和类型前后值，门户只显示事件，维护者无法看到对照。补对象数据来源和全局源端变更复用的详情，未改变自动替换、发布门禁或运行判定。

- **2026-12-30 · P1-20/27 · GREEN/SAVE · 本轮执行者** — 比较详情显示表、疑似旧列→新列、类型前后值，且对象页只在相关对象/表中展示，门户挂载 **20 过**。B4 主套件修了两字按钮匹配、等待数据刷新、Core 单节点两行文字、结构导入测试结束后撤销和版本自备有效差异。先按上条 F1 命令重跑绑定→漂移；不并行占用重型夹具，不复用旧服务。

- **2026-12-30 · P1-27 · VERIFY · 本轮执行者** — F1 重跑 `b74s2ljei` 已启动，待结果。B5 原型规则 **47 过**（Node `--experimental-test-coverage --test-reporter dot`，退出 0）；`git diff --check` 退出 0，仅行尾格式提示。本机未装 `coverage`、`pytest-cov`，也无对应缓存，尚无全量覆盖率证据。

- **2026-12-30 · P1-27 · RED/CLAIM · 本轮执行者** — `main@e56536a`，保留现有工作树。F1 `b74s2ljei` 退出 1（244.30s）：字段绑定、读取确认和 SQL 草稿覆盖已走通，发布页已显示 `99.2.0` 上线；返回查询时页面快照仍是 API，150s 总限时到达。先在 `studio-f1.spec.ts` 记录激活响应与返回时目录响应，区分尚未重取、服务端活动版本不符或 UI 未采纳；全程保留业务断言。现门户类型检查退出 0。定向评审另发现搜索失效未解锁、失败追踪错误开放证据详情、换对象残留选表，诊断跑完再改对应页面。

- **2026-12-30 · P1-27 · SAVE · 本轮执行者** — F1 保留所有业务断言，新增激活响应与返回后运行目录一致性断言；总预算 240s，单次返回目录等待 25s，仍以实际响应/可见状态推进。按上文 F1 隔离命令执行，不并行运行 B2 或主浏览器套件。

- **2026-12-30 · P1-23/24/26/27 · RED · 本轮执行者** — F1 `b125ddrt2` 退出 1（194.06s），浏览器确认激活请求成功并显示新标签；在返回查询浏览后 25s 没有 `/runtime/object-types` 请求，快照仍是旧 API 集合，不是 SQL 发布失败。另有 3 个挂载文件 **9 过 / 5 失败**，复现过期搜索继续锁住新查询、忙时快捷键仍改输入、失败只读审计误开放详情、对象切换继承表级漂移，以及草稿请求预览晚到串对象。按原范围修复，继续以 Chrome 验证新集合和 F1，不能用组件测试替代。

- **2026-12-30 · P1-23/24/26/27 · GREEN · 本轮执行者** — 挂载测试精确复现 Vben 在首次挂载后纳入 KeepAlive，造成原 hook 将第一次返回当成初次进入而不查目录。现由路由返回触发重检，同集合保留结果；查询加载有所有者，旧回执无法锁住或取消新查询，忙碌时快捷键不改输入。失败追踪仅开放只读审计；模型数据来源切对象/草稿时清选表，忽略旧列请求，以 `draftId + etag + typeId` 预览并拒绝过期回执。全部门户挂载 **25 过／6 文件**。按上文 F1 隔离命令复跑；接着全量主浏览器、最终 B3 和 B2，不并行重型夹具。

- **2026-12-30 · P1-27 · VERIFY · 本轮执行者** — 最新门户 `pnpm typecheck` 退出 0；F1 Chrome 重跑 `by3duq17c`。隔离构建与完整 B2 还未复跑，未视为通过。最后一次全量 B2 仍是 285 过 / 2 失败，本轮定向修复证据不是全量替代。

- **2026-12-30 · P1-27/F1 · VERIFY · 本轮执行者** — `by3duq17c` 退出 0：隔离 Chrome F1 **1 过**，pytest **1 过**（205.74s，已有 Starlette 警告）。实际绑定预览取消不写、确认后刷新可见；SQL 草稿不影响 API 上线，激活后查询重取新集合；S1 参数化预览与 SQL 工单有截至时间，S2 实际目录漂移后只停止 SQL 工单分支，员工组织 API 仍成功，精确查询/局部图谱/业务验证都能追到各自只读审计。未用拒绝注入。B5 47 过（原型行 94.30%、分支 87.12%，非全工程覆盖率），Node helper 12 过；`git diff --check` 退出 0，仅换行提示。下一条：K 下用 pnpm 11、清继承 `ONTOCORE_`，`PLAYWRIGHT_CHANNEL=chrome ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider -s 'tests/integration/studio_browser.py::test_studio_browser[studio]'`。

- **2026-12-30 · P1-27 · RED/BLOCK · 本轮执行者** — 主 Chrome `bzngvud5w` 退出 1，**21 过 / 1 失败**（pytest 429.90s）；唯一失败在版本只发布/上线/恢复用例，页面持续显示“当前上线：尚未激活 · 代次 0”，与夹具已断言激活成功的当前指针不一致。尚不能归因等待或页面，先为该次进入加实际 current-release 响应断言并定向复跑。B1 最新 **155 过 / 140 跳过**（5.10s）。代码评审 Agent 遇到 API 429，未交付新审查结论；不当作评审通过或用户批准，保留审查项自行验证。

- **2026-12-30 · P1-20/27 · SAVE · 本轮执行者** — 新增独立 C 浏览器旅程，计划验证采集失败保留原绑定、疑似改名不自动替换、人工预览确认 `assignment_to → assignment_user_id`、校验并发布、SQL 读取、撤销使旧绑定和告警重现、运行指针不变。E2E 夹具新增仅测试用的 `ONTOCORE_E2E_GREP` 定向选择；默认仍完整执行。当前定向版本用例 `b3w01ij68` 在跑，先取证据再决定页面修复。下一命令沿用主套件 fixture，环境 `ONTOCORE_E2E_GREP='版本只发布不切换'`。

- **2026-12-30 · P1-22/27 · SAVE · 本轮执行者** — 定向版本用例 `b3w01ij68` 已通过当前指针读取、校验、发布、激活、草稿增改，失败时“恢复预览”已按、正在读取版本信息。下一次 `bqlww27tu` 证明发布成功且提示“已发布，暂不上线”，失败时新行刷新未完成。已给版本首次读取、发布行、后续恢复响应增加真实事件等待，业务内容不变。浏览器合计现为 24 条。下一条继续定向版本用例，再运行 C；构建 `bhqhvqj3x` 退出 0（7871 模块）。

- **2026-12-30 · P1-27 · SAVE · 本轮执行者** — `b5s4d5c6x` 因 cwd 切到 web-antd 而收集不到 pytest 节点，退出 4，没有启动用例；`bw4c6aj8h` 已正确执行，实际过了发布、上线和草稿变更，但用例在没有点击恢复按钮时等待恢复响应，已改成等待加载和运行标签后点击真实按钮。离线原型 Chrome 两脚本 PASS；Edge `bxrpkvrjv` 及正式版本定向 `bdq53k02d` 在跑。原型的依赖通过 `NODE_PATH` 指向已安装 Playwright，不下载、不修改同事或参考项目。

- **2026-12-30 · P1-26/27 · RED/GREEN · 本轮执行者** — 版本恢复定向 `bdq53k02d` 退出 0（161.52s），实际发布/激活/恢复/撤销均保持指针。业务验证新增返回新集合撤销旧确认用例；初始 RED 5 过/1 失败，中途测试路由夹具重复对象导致未驱动监听，改成稳定响应式 route 后 **6 过**。原型 Chrome smoke/runtime PASS，Edge smoke/runtime/scenarios **10 个场景 PASS**（含 320–1920 宽度和关键操作）。B3 已退出 0。C 浏览器 `bs5c7i9r4` 在跑，再跑完整主套件及 F1/C 后启动全量 B2。不得将原型结果冒充正式门户。

- **2026-12-30 · P1-20/27 · SAVE · 本轮执行者** — C 首轮 `bs5c7i9r4` 因筛选 `^C 从失效绑定` 未匹配而退出 1（未进入页面），改用完整测试标题。新增用例 `bkamuxovq` 正在跑；为使原型 C 完整，另补撤销→重新修复→再校验断言，本轮正在运行的是保存前版本，结束后须以最终文本重跑。门户挂载当前 26 过、Node 12 过；版本恢复定向通过。全量 B2 尚未启动。

- **2026-12-30 · P1-20/27 · RED/SAVE · 本轮执行者** — C `bkamuxovq` 已实际走完初始绑定与激活、失败/恢复采集及漂移，退出 1 只因总览额外断言 `assignment_to` 为 cell；快照表明漂移段落已正确显示旧列、疑似新列、无自动替换、两类阻断与修复入口。改成按真实记录结构断言并点击去修复，未改产品来迎合该测试。最终 C `b2mrvqpkp` 在跑，含撤销后重新修复与校验；最新 `pnpm typecheck` 退出 0。原型浏览器复跑需 `NODE_PATH` 指向门户已安装 Playwright，本次使用本机 `playwright@1.63.0` 的 pnpm 依赖目录，无安装或外发。

- **2026-12-30 · P1-27 · SAVE · 本轮执行者** — 新增 768px 正式模型工作台溢出断言 `bniuni0vg`，待真实测量；C 最终流程 `b8nsrxxhf` 亦在跑。两项都使用同一回环夹具，若端口争用只记环境失败并重跑，不把争用当业务结论，也不停外部进程。B2 仍待全部浏览器任务结束后启动。

- **2026-12-30 · P1-27 · BLOCK · 本轮执行者** — `bniuni0vg` 与正在执行的 C 争用了 8787，绑定失败退出 1，未进入浏览器或产生宽度证据；不能用作布局结论。没有停止或接管其他进程，接下来严格等 `b8nsrxxhf` 退出再单跑窄屏；B2 同样串行。前述“可串行”描述不构成当前测量通过。

- **2026-12-30 · P1-19/27 · RED/SAVE · 本轮执行者** — 串行窄屏 `br9vp43ha` 已实测：768px 视口主区域 `scrollWidth=900`，非环境失败。模型固定三栏与画布固定双栏缺断点，新增 `studio.css` 局部中等/窄屏布局，页签可横滚，不搬原型样式。同一用例 `bcrop92nw` 复跑。C `b8nsrxxhf` 在绑定页已确认两处失效告警，失败只由旧列名多处匹配，已精确对照 `assignment_to → assignment_user_id`。内核 B1 再跑 **155 过 / 140 跳过**（2.20s）。下一：窄屏回执→C 最终流程→完整浏览器→全量 B2。

- **2026-12-30 · P1-19/27 · VERIFY · 本轮执行者** — `bcrop92nw` 退出 0（97.09s），Chrome 768px 主区域不再溢出。`studio.css` 现有模型中等/窄屏重排，画布双栏在 ≤900px 改单列。C 最终 `bu07qvpm6` 仍在跑。源码扫描没有把旧未注册 `RuntimeEngine` 骨架当作正式路由；正式授权读取与动作仍通过现有已发布注册表，未扩展现场边界。下一：C 结果→完整主套件→完整 f1→B2。

- **2026-12-30 · P1-20/27 · CLAIM · 接续本轮** — 复核 `main@e56536a` 和未提交/未跟踪文件；8787/5177 无监听，`docker ps` 未列出 Testcontainers 活动容器。C `bu07qvpm6` 在页面过渡期间误匹配离开和进入页面；`bkvjdha0v` 误取第一条新增列；`bro43d9m9` 退出 1（176.39s）停在失败采集后仍显示「未采集」，尚无 POST/GET 证据，不能判定是采集还是刷新。按原型 B/C 分离失败采集、未修阻断、确认→撤销→再修→发布；C 单独使用新库/桶，不与 F1 共用变更状态。先还原 CSS 意外遗漏的 `.preview-box`，保留 768px 修复。已有新样例命名断言尚未跑，先复跑 `cd apps/ontology-kernel && py -3.12 -m pytest -q -p no:cacheprovider tests/test_p118_master_data_and_tickets.py`，不改历史制品或放宽读范围。`gh` 当前不可用，既有本地开源参考仍只读；本次先复用现有夹具和发布映射。B2 尚未启动。

- **2026-12-30 · P1-18/20/27 · RED/SAVE · 接续本轮** — 命名定向 5 过/1 失败（0.82s），`KeyError: 'assigneeEmployeeCode'`；还未修改生产字段。恢复 `.preview-box`；`studio-c.spec.ts` 独立新库/桶，复用建绑定/发布步骤；断言采集 POST 与匹配同一快照的 GET、失败不误判删列、真实阻断/撤销与恢复。首跑：在 K 清继承变量并前置 pnpm 11，`PLAYWRIGHT_CHANNEL=chrome ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider -s --tb=short 'tests/integration/studio_browser.py::test_studio_browser[c]'`。不与其它重夹具并发。

- **2026-12-30 · P1-18 · CONTRACT/RED · 接续本轮** — 新语义字段按已发布对象属性和 `resultMap` 输出；原始合成 API 键 `assigneeCode`/`reporterCode`、动作回执、投影和历史制品保持原样。原始样例断言不充当发布契约验收；补发布形态用例。`py -3.12 -m pytest -q -p no:cacheprovider tests/test_reverse_graph_reads.py -k reporter_employee_code` 在两条实际路由均因 `missing_key` 失败（2 失败）：反向关系硬编码旧的语义名，SQL 筛选也要求旧别名。本步仅允许两个已定义业务属性键，反查仍要求已发布过滤映射和原能力授权；SQL 本人范围继续严格取登记物理报告人列，禁止用语义映射代替所有权校验。不迁移已发布制品。C `b15ss90oi` 正在使用原浏览器准备模型验收，不与另一个重夹具并发。

- **2026-12-30 · P1-18/20/27 · GREEN/SAVE · 接续本轮** — 命名只读单测/API、SQL 路径与旧字段保留：`py -3.12 -m pytest -q -p no:cacheprovider tests/test_reverse_graph_reads.py tests/test_read_routing.py` 30 过。C 独立夹具首跑 `b15ss90oi`（283.39s）已实际通过失败采集、阻断、确认、撤销、重发激活和 SQL 恢复的网络断言；最后严格定位把同一结果行的两个值相同的单元格算作两个，改用唯一结果行。仍待最终 C 通过。只读审查已启动，无并行写。候选当前字段默认值增加 RED，先运行 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider tests/integration/test_exchange.py::test_catalog_table_and_text_candidates_stay_separate`。

- **2026-12-30 · P1-18/20/27 · RED/VERIFY · 接续本轮** — 候选生成 PG RED 1 失败（26.76s，缺两个现行语义名），调整为新建默认新名、已有旧属性仍按其稳定 ID 使用；B1 **157 过 / 142 跳过**（2.86s）。独立读审未发现范围扩大，建议覆盖未显示报告人时的证据回读和当前字段正反向；已补无投影报告人的同主体回读/身份变化拒绝断言，以及新旧制品 API/SQL 定向 PG、C/F1 当前字段夹具。下一步定向 PG：`ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_authorized_reads.py::test_reverse_graph_uses_released_scoped_resolvers tests/integration/test_exchange.py::test_catalog_table_and_text_candidates_stay_separate tests/integration/test_exchange.py::test_mixed_materials_bind_existing_incident_fields_without_changing_route`。随后 Chrome B4 依次 C、F1、主套件；全量 B2 不并发。P1-14 仍未联调。

- **2026-12-30 · P1-20/27 · RED/GREEN · 接续本轮** — 真实 C 的首次失败不能断定为采集故障，但挂载延迟复现独立证实：采集中仍显示上次状态、读回时会误写「未采集」且按钮可重复触发。延迟用例 1 失败/3 通过后补采集/回读明确状态、单飞控制及包上下文检查；六组挂载 **27 过**（8.12s）。Node helper **12 过**，Playwright 列出三套 25 条。离线规则 **47 过**（加载模块行 94.30%、分支 87.12%、函数 97.40%）。定向 PG `bzmlr31cx` 与 B3 `bxht3kpsu` 执行中，B3 不占浏览器端口；二者结束后串行 B4。最新 C 改用唯一结果行定位。下一条 B4 见 §3 三个 pytest 节点。

- **2026-12-30 · P1-18/25/27 · VERIFY · 接续本轮** — 定向 PG `bzmlr31cx` **6 过**（321.58s，退出 0），包含新旧发布语义各走 API/SQL 的反查、本人精确读取/证据；新建候选使用当前名、已有混合字段绑定 ID 保持原样。下一条在 K 清 `ONTOCORE_`、前置 pnpm 11 后跑 `PLAYWRIGHT_CHANNEL=chrome ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider -s --tb=short 'tests/integration/studio_browser.py::test_studio_browser[c]'`，C 回执后再跑 F1 与主套件。

- **2026-12-30 · P1-27 · VERIFY/SAVE · 接续本轮** — B3 `bxht3kpsu` 类型检查及隔离构建退出 0（7871 模块，Vite 22.89s；仅保留既有弃用提示）。C Chrome `b6zbxg8ft` 启动于定向 PG 结束后；实际回执未到。浏览器 C/F1 使用现行语义字段，主套件保留旧制品命名回归。禁止重开正在执行的夹具。下一条：C 结束后同命令将 `[c]` 改 `[f1]`，再跑 `[studio]`；三项退出后 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider --tb=short` 全量 B2。

- **2026-12-30 · P1-27 · BLOCK/CLAIM · 接续本轮** — C `b6zbxg8ft` 退出 1（56.49s），在 fixture 绑定 `127.0.0.1:8787` 收到 `WinError 10013`，未启动浏览器。`netsh` 证实 Windows IPv4 TCP 保留 `8759–8858`，`netstat` 未见 8787/5177 监听。定向 PG/B3 均已结束，局部 ESLint 13 错/1 警告。核对 `main@e56536a` 和既有未提交改动。仅调整 B4 内核监听及隔离 Vite 代理，不更改 Windows 保留范围、不复用未知内核、不改变常规开发代理与默认端口；先加端口隔离回归，再修触达文件 lint。C/F1/主套件串行，之后 B2。

- **2026-12-30 · P1-27 · CONTRACT/RED** — B4 由 OS 在 `127.0.0.1:0` 分配端口，保持原 socket 到 Uvicorn 就绪，子进程只传 fixture 端口编号。隔离 serve 校验必填端口，三个路由固定回环地址；build 不依赖该端口。常规 Vite 不改。`node --test scripts/isolated-kernel-proxy.test.mjs` 先验缺少代理配置实现（退出 1）；既有 B4 红证据为上述 10013。已先在三份触达文件应用 ESLint 局部修复，五文件复查退出 0。

- **2026-12-30 · P1-27 · SAVE/GREEN** — fixture 将已持有的回环端口传给隔离 Vite，并先对该 listener 做限时 `/health`，禁用环境代理。Node 端口契约 2 过、脚本 ESLint 退出 0；本机 OS 端口分配成功，5177 未见监听。启动顺序 C → F1 → studio（不失败续跑），再决定是否进入全量 B2。B3 隔离 typecheck/build 复验在浏览器后运行，避免并发修改 Vite 缓存。B4 任务 `b4yld9tza` 已启动：在 K 清除继承的 `ONTOCORE_*` 并前置 pnpm 11，`PLAYWRIGHT_CHANNEL=chrome ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -p no:cacheprovider -s --tb=short -x 'tests/integration/studio_browser.py::test_studio_browser[c]' 'tests/integration/studio_browser.py::test_studio_browser[f1]' 'tests/integration/studio_browser.py::test_studio_browser[studio]'`。运行中不重复启动。

- **2026-12-30 · P1-27 · VERIFY** — 已按 §3 本次复跑 B1 **157 过/142 跳过**（未启用 Docker，5.83s）、B5 **47 过**（原型加载模块行/分支/函数覆盖率 94.30%/87.12%/97.40%）、Portal Node helper 与端口契约 **14 过**、六组实际组件挂载 **27 过**（8.39s）。B4 仍以 `b4yld9tza` 最终回执为准；B2 未启动。

- **2026-12-30 · P1-27 · VERIFY** — 端口夹具独立审查无问题：原 listener 生命周期、三个回环代理覆盖、5177 strictPort、隔离 build 与常规入口保持；未把静态合并检查当成真实 B4。B3 `pnpm typecheck` 本次退出 0，隔离 build 待 Chrome 后复跑。只读复审模型目录的加载与写后回读范围，不启动其它夹具。

- **2026-12-30 · P1-20/21 · CLAIM/CONTRACT** — 同一 `main@e56536a`；复审复现四项：离开模型后采集回读丢失、切换包时采集中状态串包、旧路由差异在另一对象仍可确认、被引用对象错误携带容器草稿预览。单写者范围：`model.vue`、`store/studio.ts` 必要保护与挂载测试；先加 RED，不在活动 B4 期间改其运行的源码。目录状态按包持有，未回读的包返回时更新；源请求/改路由共用意图序号，旧差异不进入待确认；导入对象只读，使用现有跳转到来源定义，不发串包预览。不改内核契约和授权范围。

- **2026-12-30 · P1-20/21 · RED** — 改挂载为实际模型 + Pinia + KeepAlive（仅内存 API），在门户根运行 `node --input-type=module -e 'import { startVitest } from "vitest/node"; await startVitest("test", ["studio-model-source.spec.ts"], {run: true}, {envDir: false});'`。退出 1：5 行为失败、4 原用例通过。分别确认缓存返回仍 complete、Core 串见 ITSM 采集中、迟到路由 diff 可确认、普通预览覆盖后续路由提示、引用对象误提供容器草稿预览。B4 未回执，只写测试和台账，本轮实现未保存。

后续每条按以下字段写普通 Markdown（不把此格式当成已发生记录）：

```text
时间含时区 · 任务/子步 · CLAIM|CONTRACT|RED|SAVE|GREEN|BLOCK|PAUSE|VERIFY · 执行者
基线：工作树 / 分支 / HEAD；原有改动和本批文件范围
已做：文件:行或复现路径；决策/剩余问题；尚未保存内容（无则写无）
证据：等级 / 执行目录 / 精确命令 / 退出码与计数或未跑原因 / 脱敏证据路径
接着做：具体动作与下一条命令；阻塞及解除条件；回退/保留范围
```
