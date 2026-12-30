# 主数据最小本体与空间治理

P1 设计基线，非已实现。按 [ADR-004](../05-adrs/ADR-004-可执行本体与联合版本.md) 和[需求矩阵](../01-requirements/需求细化矩阵.md) 区分 Core 必建结构、样例验证与真实接入。

## 1. 空间治理规则

从「本体模型 → 本体树」查看包检视器，核对维护方、依赖和已激活成员的可见场景。可在树顶或「AI 建模 → 新建本体模型」目标选择器旁新建隔离域草稿，默认引用 Core。建模不设置账号或连接凭据；真实接入另需业务键、源端读写能力和场景，并纳入运行集合。DeepSeek Harness 只通过活动集合和场景访问已登记能力，不直接访问草稿或源系统。

| 规则 ID | 规则 | 校验时机 |
|---|---|---|
| SP-01 | P1 可维护的本体包类型为 `core` / `domain`；Scenario 是成员内元模型声明 | 创建包 |
| SP-02 | `domain` 必须 imports Core；Scenario 为所属成员声明最小使用范围，只能引用 imports 闭包里的要素，不独立发布 | 保存 / 发布 |
| SP-03 | imports 无环，禁止反向依赖（Core 不得 imports Domain） | 保存 / 发布 |
| SP-04 | Domain 不得平行定义 Employee、Organization 或用别名重造人、组织；禁止按同名静默合并 | 保存 / 发布 |
| SP-05 | Scenario 只引用和裁剪，不复制类型或编排流程 | 保存 / 发布 |
| SP-06 | 跨包关系两端、解析器、规则、场景引用必须能在本包与 imports 闭包内唯一解析 | 保存 / 发布 |
| SP-07 | Release 不可改，新草稿从冻结成员 fork；P1 在线 ReleaseSet 恰为 `core` + `itsm` 同标签、锁定确切 Release | 发布 / 激活 |
| SP-08 | 包 key 小写蛇形或短名：`core`、`itsm`、`fin`；IRI `https://omp.local/ontology/{key}#` | 创建 |

**冲突策略**：Domain 需要「运维组」时，应引用 `core:Organization` 或显式声明子类 `itsm:SupportGroup`，扩展字段挂在子类上，不修改 Core。`elementId` 跨改显示名和版本稳定，修改创建新 `revisionId`。P1 不改 `localName`；换技术名须废弃、新建并迁移引用。包内其他元素按 `packageKey + localName` 限定，属性按 `ownerTypeId + localName` 限定，员工和组织的 `name` 各自独立。

## 2. P1 主数据对象范围

P1 主数据只保留组织和员工，见 [ADR-006](../05-adrs/ADR-006-核心本体仅保留组织与员工.md)。包键仍为 `core`，显示名为「主数据」。

| 对象 | P1 要求 |
|---|---|
| Organization、Employee | 完整属性、关系、权威来源、访问方式与新鲜度，必需读法有解析器 |

客户、合同、产品、订单、项目、资产不进入本期主数据。后续业务域若需要共享对象，按该域真实主数据单独立项。Supplier、Location、Document、Event 同样不作 P1 菜单。

## 3. 对象明细

### 3.1 Organization（组织）

| 项 | 值 |
|---|---|
| localName | `Organization` |
| 主键 | `orgCode` (string) |
| 权威 | MDM / HR（虚拟） |
| 色板 | `core.blue` |

| 属性 | 类型 | 必填 | 映射 |
|---|---|---|---|
| orgCode | string | 是 | 虚拟 → HR/MDM 组织编码 |
| name | string | 是 | 虚拟 |
| parentOrgCode | string | 否 | 虚拟；与关系可双存 |
| orgType | enum | 否 | 部门/公司/小组… |

| 关系 | 基数 | 对端 |
|---|---|---|
| `partOf`（隶属于） | N:1 | Organization |
| `hasMember`（反向由任职表达） | — | 见 Employee |

Interface：`Identifiable`（要求主键属性）。

### 3.2 Employee（员工）

| 项 | 值 |
|---|---|
| localName | `Employee` |
| 主键 | `employeeCode`（人员编码）。各业务系统共用这一套，不做身份对照 |
| 权威 | HR |
| 色板 | `core.purple` |

| 属性 | 类型 | 必填 |
|---|---|---|
| employeeCode | string | 是。显示名「人员编码」 |
| name | string | 是 |
| orgCode | string | 任职关联键；承诺 `worksIn` 时必需，缺码须解释未解析 |
| email | string | 否 |
| mobile | string | 否 |
| status | enum | 否（在职/离职） |

| 关系 | 基数 | 对端 |
|---|---|---|
| `worksIn`（任职于） | N:1 | Organization |

Interface：`Identifiable`、`HasOwner`（可选，P1 可只挂 Identifiable）。

## 4. 内置 Interface（P1）

| Interface | 要求 | 用途 |
|---|---|---|
| `Identifiable` | 恰好一个主键 Property | 所有 ObjectType |
| `HasLifecycle` | 存在 `status` 类属性 | 工单投影、合同等 |
| `HasOwner` | 存在指向 Employee 或 Organization 的负责关系 | Agent 统一「找负责人」 |

P1 不实现 Interface 的自动属性注入；只做「声明实现 + 发布检查缺属性则失败」。

## 5. Domain=`itsm` 与 Core 的衔接（摘要）

| itsm 元素 | 与 Core |
|---|---|
| 报告人 / 处理人 | Link → `core:Employee` |
| 处理组 | Link → `itsm:SupportGroup`（`auth.group.id`）；不能把处理组 ID 或组名当成 `core:Organization.orgCode` |
| Incident 投影类型 | 仅 Domain；不进 Core |
| 禁止 | `itsm:Employee`、`itsm:Person` 平行类 |

`employeeCode` 为字符串，与 ITSM 用户 ID 同一编码，仅允许可逆无损格式转换。有有效编码的登录账号以 `operatorId=employeeCode` 给本人建单。缺编码不能提交，不接受代填报告人。L1 必须预览、明确确认、提交。本期不按角色裁剪查单或催办。

主数据对象通过已登记的只读 get/list Function 解析，按实际支持的读法分别绑定。`partOf` 可按 `parentOrgCode → Organization.orgCode`，`worksIn` 可按 `Employee.orgCode → Organization.orgCode`；反向 `hasMember` 必须另有解析声明，不能因存在正向关系就列出所有员工。`assignedTo` 只有姓名无编码时解释未解析，不猜人。`defined` / `bound` / `verified` 分层，`sample` 和 `live` 证据分列；处理人编码实际返回仍待联调。详见 [映射与实例化](./映射与实例化设计.md)、[ITSM 适配器附录](./附录-ITSM适配器契约.md)。

## 6. Scenario 示例（轻量声明）

| Scenario | 允许范围上限示例 | 约束 |
|---|---|---|
| `itsm-self-service` | 本人报障必要字段、`create_incident`；可纳入相似历史或知识摘要 | 不展示查单、催办 |
| `itsm-ops-inquire` | 只读查单、工单列表、相似及知识摘要；故障单、员工、组织、CI 必要字段与 `assignedTo → worksIn` | 逐跳提供来源、时间与证据，不因可见类型而开放全量数据 |
| `itsm-follow-up` | 原故障单的必要状态、只读前置检查和 `urge_incident` | 规则与 L1 确认不豁免 |

`scenarioKey` 定位随 `itsm` 修订发布的声明，不作为第三个活动包。按当前 ReleaseSet 中显式登记的对象、属性、关系路径、Function、Action、规则与证据要求，取场景白名单。不得由一跳邻居自动扩大范围；未知场景或路径不放行。Context Pack 与执行期都核验。

## 7. 发布检查增补项

| 项 | 条件 |
|---|---|
| `core_a` | 组织与员工两类型、字符串主键、必备属性、层级与任职关系及必需读法完整 |
| `meta_complete` | 所有 ObjectType 实现 `Identifiable` |
| `no_dup_person` | Domain 包无员工或组织平行类，合法扩展须声明 subClassOf |

上述均为必检，只接受 `pass`；缺任一类、检查缺失、跳过或用警告替代均阻断。两稿任一变化使联合报告失效。

## 8. 验收

- PQ-2、AQ-6：`itsm` imports `core`；无第二套员工，编码保留前导零。
- PQ-1、PQ-7：画布打开 `core` 可见组织和员工圆形节点；打开 `itsm` 可见引用的 Core 端点。样例从故障单逐跳查到员工、组织及证据；缺码时停止并解释。
- 更换 Scenario 后 Context Pack 与执行路径同步收窄，不能靠场景名扩大能力。
- PQ-10：OA 仅离线复用同一 Core、人和组织解析器、已有页面与五工具契约，不增加在线成员或第二套员工，不声称 OA、财务已真实接入。
