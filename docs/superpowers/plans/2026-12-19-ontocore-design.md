# OntoCore 设计与原型 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在现有 P1 设计及离线原型中走通“定义处理人关系→查实例→验证→发布→确认动作”，不把演示当成生产实现。

**Architecture:** 需求和 ADR 明确范围，详细设计定义跨模块契约；静态 Vue 页面用本地不可变样例模拟草稿、发布集合和运行状态，不连接业务系统。所有编辑限 ontology，保留 apps 的 S0 实现。

**Tech Stack:** Markdown、Vue 3 Global、原生 SVG、Node test、Playwright。

---

- [x] 基线：更新 01-requirements、02-architecture、05-adrs；确认 employeeCode 与 ITSM 同码，确认本人且有人员编码的员工均可为本人报障。通过[可执行本体与验收样例](../../07-engineering/可执行本体与验收样例.md)追踪 PQ/AQ。
- [x] 存储和服务设计：对齐 DDL、联合发布、MCP、运行时和接入契约；明确导入、版本固定、激活失败保留当前组、缺码和重复确认的验收。
- [x] 编写模型和浏览器回归，先验证旧行为的缺口，再验证修复，包括原样传递单号与整组切换失败。
- [x] 将静态原型拆为样例与规则 `model.js`、建模与治理 `studio.js`、画布 `graph.js`、业务验证 `verify.js` 与 `studio.css`；保留 `file://` 与本地 vendor，核对完整、缺码和已关闭路径。
- [x] 对齐 Studio、门户、AI、投影与实施任务；运行 11 个模型单测和 Chrome、Edge 浏览器回归，检查文档链接、JSON 示例和[原型截图](../../04-prototype/README.md)。工作区非 Git 仓库，不提交。

本计划的完成仅覆盖设计与离线原型；产品实现继续按 [E1–E5](../../02-architecture/实现启动说明.md) 及[阶段门禁](../../04-prototype/阶段门禁.md)独立验收。
