# OntoCore 本体构建平台

本仓库 `gyx-ontology` 维护本体构建平台的设计、原型和实现。**现行 P1 评审设计 · 2026-12-26。** 平台支持多域本体；ITSM 是首个业务样板，OA 仅离线验证复用。设计、可点击原型和现场联调是不同阶段。

| 目录 | 内容 |
|---|---|
| `docs/` | 需求、架构、详细设计、静态原型、ADR 与工程规格 |
| `apps/ontology-kernel` | FastAPI 内核：草稿建模、本地登录、联合发布与运行时；进度以台账为准 |
| `apps/portal-web` | Vue Vben Admin 5.x 门户：四组九入口；按差量计划验收主流程 |

## 客户评审

1. [客户版 Word：OntoCore 本体构建平台客户评审方案](docs/03-detailed-design/OntoCore本体构建平台客户评审方案.docx) — V0.3 平台样子确认稿，可直接发送客户或上传飞书；正式门户截图已内嵌，另附[同名 Markdown](docs/03-detailed-design/OntoCore本体构建平台客户评审方案.md)便于编辑。样例走通不等于现场验收。
2. [功能详细设计与 UI 评审](docs/03-detailed-design/README.md) — 完整的一份评审稿，从九个目标菜单、建域及 AI 建模主路径，走到发布、查询浏览、验证与审计；文末有评审议题与走查脚本。
3. [技术选型](docs/02-architecture/技术选型.md) — 门户、内核、存储、运行、身份与明确不采用方案；文末有 T1–T11 评审议题。样例实现不等于现场接通。
4. [打开离线原型](docs/04-prototype/index.html) — 用 Chrome 或 Edge 打开，保留同目录资源。[操作指引](docs/04-prototype/README.md)说明环境和限制。原型不是上线或现场验收证据。

## 内部研发

| 目的 | 入口 |
|---|---|
| 产品需求和术语 | [需求矩阵 PQ-1～10、AQ-1～6](docs/01-requirements/需求细化矩阵.md) · [术语](docs/01-requirements/术语表.md) |
| 架构和阶段决策 | [平台概要](docs/02-architecture/本体构建平台概要设计.md) · [技术选型](docs/02-architecture/技术选型.md) · [ITSM 样板](docs/02-architecture/ITSM钢研侠域样板与集成概要设计.md) · [联合发布决策](docs/05-adrs/ADR-004-可执行本体与联合版本.md) · [中台 SQL 取数](docs/05-adrs/ADR-005-中台SQL实例取数.md) · [主数据范围](docs/05-adrs/ADR-006-核心本体仅保留组织与员工.md) |
| 新业务域接入 | [新业务域接入操作与开发指南](docs/07-engineering/新业务域接入操作与开发指南.md) — 九菜单目标、OA/ITSM 双线走查、前后端接口和现场验收 |
| 研发规格 | [内部研发参考](docs/07-engineering/README.md) — 页面实现补充、API、DDL、运行与集成、制品、验收样例及任务切片 |
| 开发排期与交接 | [P1 新版差量实施与交接台账](docs/superpowers/plans/2026-12-26-p1-design-delta-delivery.md#resume) — 当前接手点、任务、必留证据和下一条命令；[Agent 接手规则](AGENTS.md) |
| 实施与验收 | [E1–E5 顺序](docs/02-architecture/实现启动说明.md) · [S0–S7 任务](docs/07-engineering/实现任务拆分与验收清单.md) · [阶段门禁](docs/04-prototype/阶段门禁.md) · [现场待确认](docs/02-architecture/待确认与后续细设清单.md) |

`docs/06-others` 为参考资料；`docs/superpowers/plans` 中以上表所链台账跟进当前排期，其余规划记录不作为客户评审稿或现行契约。[实现工程](apps/README.md) 的 P1 验证进度见台账。密钥只放本地 `apps/ontology-kernel/.env`，勿提交。
