# ITSM 真实本体与数据设计

2026-12-23 · 运维域设计基线。表名、字段、单号规则和状态文案以本仓库对照的真实 ITSM 工程为准：`itsm-ops`（`itsm-woms` / `itsm-kms` / `itsm-sc`）与 `new-itsm-web`。同事原型 `ontocore-obda-prototype.html` 只参考对象集合（故障、请求、问题、变更、配置项、知识），不引入其中的 ERP 目录、Release / Alert / 巡检 / 值班、假实例量和已接通声明。

本文件描述**真实要对接的业务数据**。离线原型使用真实表名、列名和 `GZ` 单号规则，实例行仍是受控样例，不代表 live 已联调。运行契约见 [ITSM 跑通口径](./ITSM域详细设计-跑通口径.md) 与 [适配器附录](./附录-ITSM适配器契约.md)。

## 1. 源系统事实

| 事实 | 源码锚点 | 本体用法 |
|---|---|---|
| 故障单类型码 `GZ`，单号如 `GZ00000001` | `WorkOrderType.Incident`，`IncidentController` 示例 | `itsm:Incident.ticketNo`，原样传递，保留前导零 |
| 服务请求 `FW`、问题 `GY`、变更 `BG` | `WorkOrderType` | 对应 ServiceRequest / Problem / ChangeRequest |
| 工单公共主表 `ws_order_instance` | `OrderInstancePO` | 单号、标题、状态、处理人、处理组、报告人、关闭说明、优先级、配置项 |
| 故障扩展表 `ws_incident` | `IncidentPO` | 分类、渠道、影响、紧急度、关联问题/变更、联系电话 |
| 报表视图 `view_incident_gz` | `IncidentGzPO` | 只作报表对照，不作建模主表 |
| 服务请求扩展 `ws_sc_request` | `ScRequestPO` | ServiceRequest |
| 问题扩展 `ws_problem` | `ProblemPO` | Problem |
| 变更扩展 `ws_change_request` | `ChangeRequestPO` | ChangeRequest |
| 知识 `kb_knowledge` | `KnowledgePO` | KnowledgeArticle，业务键 `number` |
| 服务目录 `sc_catalog` | `CatalogPO`，主键 `sys_id` | ServiceCatalog |
| 用户 `auth.authuser` | `AuthUser.id / username / fullname` | 映射到 `core:Employee.employeeCode`（与 ITSM 用户 ID 同码，按字符串保留） |
| 处理组 `auth.group` | `Group.id / name` | `itsm:SupportGroup.groupId`，**不是** `core:Organization.orgCode` |
| 工单-CI 关联 `ws_cmdb_ci` | `CmdbCiPO.ciItem` | 关联表，不是 CI 主数据 |
| 查单 | `GET /order/queryTicketInfo4Dify?number=` | 返回 `number`、中文 `status`、`shortDescription`；`assignmentTo` 被转成姓名 |
| 建单 | `POST /order/incident/createIncident4Dify` | `IncidentExternalCreationVO`：category / shortDescription / description / impact / urgency / createdBy / reporterBy / channel |

故障单状态（`queryTicketInfo4Dify`）：1 新建、2 处理中、3 搁置中、4 已解决、5 关闭、6 取消。可催办：新建、处理中、搁置中。

物理主键 `id` / `ws_order_instance_id` 不是业务身份。故障单、服务请求、问题、变更都以 `number` 为业务键。

## 2. 运维域对象

`itsm` imports `core`。员工、组织只在 Core 定义。P1 运行主路径仍是故障单查单、两跳处理人、本人建单和原单催办。其余对象先完成真实定义与表映射；未配置实例源的对象不得伪造实例。

| 对象 | 业务键 | 权威表 | 定义 | 实例查询 |
|---|---|---|---|---|
| `Incident` 故障单 | `ticketNo` ← `number` | `ws_order_instance`（`type='GZ'`）JOIN `ws_incident` ON `number` | 服务中断或质量下降时的报障记录 | 默认 `get_incident` / `query_incidents`；可改中台只读 SQL |
| `ServiceRequest` 服务请求 | `ticketNo` ← `number` | `ws_order_instance`（`type='FW'`）JOIN `ws_sc_request` | 账号开通、软件安装等标准化申请 | 未配置 |
| `Problem` 问题单 | `ticketNo` ← `number` | `ws_order_instance`（`type='GY'`）JOIN `ws_problem` | 根因分析与预防改进 | 未配置 |
| `ChangeRequest` 变更单 | `ticketNo` ← `number` | `ws_order_instance`（`type='BG'`）JOIN `ws_change_request` | 受控变更 | 未配置 |
| `ConfigurationItem` 配置项 | `ciId` ← `ws_order_instance.configuration_item` 或 `ws_cmdb_ci.ci_item` | CI 主数据不在本 ITSM 仓；`ws_cmdb_ci` 只保存工单关联 | 受影响或变更涉及的配置项 | 未配置 |
| `KnowledgeArticle` 知识文章 | `knowledgeNo` ← `kb_knowledge.number` | `kb_knowledge` | 已发布排障知识 | 摘要走 `search_ops`，不假装全量实例已接通 |
| `SupportGroup` 处理组 | `groupId` ← `auth.group.id` | `auth.group` | 工单分派组 | 未配置；不能把组名当成组织编码 |
| `ServiceCatalog` 服务目录 | `catalogId` ← `sc_catalog.sys_id` | `sc_catalog` | 服务目录主数据 | 未配置；可由中台表新建 |

不纳入本期运维域：交维单 `JW`、工单任务子类型、SLA 定义表、同事原型中的 Release / AlertEvent / InspectionTask / OnCallShift / MaintenanceWindow。

### 2.1 Incident 属性与列

建模目录把故障单主表登记为 `ws_order_instance`。分类等扩展列来自同号 `ws_incident`。平台生成的 SQL 预览只展示已绑定列；正式实现必须按 `number` 关联扩展表，并过滤 `type='GZ'`。

| 中台列 | 属性 | 来源 | 运行用法 |
|---|---|---|---|
| `number` | `ticketNo` 故障单号 | 主表 | 精确查单业务键 |
| `short_description` | `title` 标题 | 主表 | 列表与详情摘要 |
| `status` | `status` 处理状态 | 主表整数，API 转中文 | 催办前重读；对象走 SQL 时须映射枚举 |
| `assignment_to` | `assigneeEmployeeCode` 处理人编码 | 主表 Long 用户 ID | 可信同码后走 `assignedTo`；`queryTicketInfo4Dify` 当前只回姓名，缺码停止 |
| `reporter_by` | `reporterEmployeeCode` 报告人编码 | 主表 | 建单报告人取当前登录账号，不取页面代填 |
| `close_notes` | `resolution` 关闭说明 | 主表 | 已解决/关闭且非空才可进入相似投影 |
| `description` | `description` 描述 | 主表 | 详情 |
| `priority` | `priority` 优先级 | 主表 | 展示与 SLA 条件 |
| `assignment_group` | `assignmentGroupId` 处理组标识 | 主表 | `assignedGroup` → SupportGroup |
| `configuration_item` | `configurationItemId` 配置项标识 | 主表 | `affectsCi` → ConfigurationItem |
| `category` | `category` 分类 | `ws_incident` | 建模与详情 |
| `impact` | `impact` 影响度 | `ws_incident` | 建单 DTO 字段 |
| `urgency` | `urgency` 紧急度 | `ws_incident` | 建单 DTO 字段 |
| `channel` | `channel` 渠道 | `ws_incident` | 建单默认 `AI` |
| `problem_number` | `problemNumber` 关联问题单号 | `ws_incident` | `relatedToProblem` |
| `change_request_number` | `changeRequestNumber` 关联变更单号 | `ws_incident` | `relatedToChange` |

未纳入首版绑定、仍属真实源字段：`contact_number`、`major_incident`、`caused_by_change_number`、`watch_list`、`reporter_phone`、`create_date`。漂移演示把 `assignment_to` 改名为 `assignment_user_id`，把 `short_description` 从 `VARCHAR(200)` 扩到 `VARCHAR(300)`，并新增 `watch_list`。

### 2.2 关系

| 关系 | 从 → 到 | 基数 | 绑定 |
|---|---|---|---|
| `assignedTo` 处理人 | Incident → Employee | N:1 | `assigneeEmployeeCode` = `employeeCode` |
| `reportedBy` 报告人 | Incident → Employee | N:1 | `reporterEmployeeCode` = `employeeCode` |
| `assignedGroup` 处理组 | Incident → SupportGroup | N:1 | `assignmentGroupId` = `groupId` |
| `affectsCi` 影响配置项 | Incident → ConfigurationItem | N:1 | `configurationItemId` = `ciId` |
| `relatedToProblem` 关联问题 | Incident → Problem | N:1 | `problemNumber` = `ticketNo` |
| `relatedToChange` 关联变更 | Incident → ChangeRequest | N:1 | `changeRequestNumber` = `ticketNo` |
| `worksIn` 任职于 | Employee → Organization | N:1 | Core，处理组不能替代组织 |

两跳问询「处理人在哪个部门」只走 `assignedTo` → `worksIn`。只有姓名、没有稳定人员编码时停止，不按姓名推断。

### 2.3 其他对象的首版属性

| 对象 | 主键及首版属性 | 目录表 |
|---|---|---|
| ServiceRequest | `ticketNo`，`title`，`status` | 原型目录可后补 `ws_sc_request`；知识材料按 `ticketNo` 对齐 |
| Problem | `ticketNo`，`title`，`status` | `ws_problem` 可后补 |
| ChangeRequest | `ticketNo`，`title`，`status` | `ws_change_request` 可后补 |
| ConfigurationItem | `ciId`，`name` | 无主数据表，不进故障单选表目录 |
| KnowledgeArticle | `knowledgeNo`，`title` | `kb_knowledge` 可后补 |
| SupportGroup | `groupId`，`name` | `auth.group` 可后补 |
| ServiceCatalog | `catalogId` ← `sys_id`，`name` ← `title` | 原型目录第二张表 `sc_catalog`，用于「从表新建对象」 |

## 3. 样例边界

离线样例单号采用真实规则，人员编码沿用与 ITSM 用户 ID 同码的演示账号：

| 单号 | 用途 |
|---|---|
| `GZ00000086` | 处理人 `10002` 李四，两跳到 `ORG-02` 信息化部 |
| `GZ00000087` | 仅有处理人姓名，缺编码，停止 |
| `GZ00000021` | 状态「关闭」，不可催办；相似方案证据 |
| `GZ00000000` | 不存在，精确查单零结果 |
| 新建单 | 模拟回执使用 `GZ` + 8 位数字，如 `GZ20000003` |

禁止再把 `ops.incident`、`INC-10086`、`ticket_no`、`assignee_code` 当作运维域权威模型。完整单号匹配 `^(GZ|FW|GY|BG)\d{8}$`（故障主路径用 `GZ`）。片段如 `000086` 不走相似检索。

## 4. 与同事原型的取舍

保留：故障 / 服务请求 / 问题 / 变更 / 配置项 / 知识 的对象划分，以及故障单到配置项、处理人的关系思路。

不采用：`incNo` / `ownerEmp` 等概念字段名、`/api/tickets/incidents` 虚构接口、CMDB 绑到 `eam.asset_card`、以及 ERP、发布、告警、巡检、值班对象。字段、单号、状态和接口以本 ITSM 仓为准。

## 5. 原型与实现边界

- 原型目录展示真实表名和列名，采集仍是离线元数据，不读业务行。
- 查询默认业务 API 样例；对象改走 SQL 时展示 `FROM ws_order_instance` 的只读预览，并标明 sample。
- `apps/` 内核本轮不改。live 联调仍受处理人稳定码、`selfList`、关闭说明回读和催办薄 API 约束。
