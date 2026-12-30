# Studio Change Review Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 把同事原型中有用的发布审阅、跨域引用和 AI 输入摘要融入现有 OntoCore 工作台，不增加导航入口或改变运行规则。

**Architecture:** 版本页用结构化净差异审核 Core + ITSM；候选与最近一次本地联合发布快照比较，历史记录固定原基线，不读当前运行指针。差异和实际结构引用是只读派生，独立于校验、权限和操作记录；AI 目标描述属于产生候选的本地任务上下文。

**Tech Stack:** 离线 Vue 3、经典 JS、CSS、Node test、Playwright / 本机浏览器。

---

## 1. 净差异与历史审阅

- [x] 在 `docs/04-prototype/tests/release-review.test.cjs` 验证字段前后值、同名属性归属、非语义排序、隔离过滤以及已删除行；加 `scenarios.cjs` 场景验证检查、基线、历史、快照定位、发布不切换。
- [x] 执行 `node --test tests/release-review.test.cjs`，观察缺少模块导致的 RED；浏览器运行新增场景，观察缺少审阅控件导致的 RED。
- [x] 实现 `release-review.js` 的纯差异与审阅状态。从 `studio.js` 的快照、草稿派生候选；`index.html` 中默认展示净差异、检查结果与历史，删除行定位基线快照，历史跳转始终只读，未净改动不能发布。保留按操作撤销，不做任意两版比较、逐条撤销或历史恢复。
- [x] 运行新增和已有版本、隔离、切换测试。

## 2. 跨域引用与 AI 摘要

- [x] 新增测试覆盖可选域说明（最长 120 字符，空值允许），按实际出边显示只读引用用法，按当前查看模型显示反向使用；AI 可选目标说明（最长 160 字符），复开批次可还原，修改说明须重生成；摘要说明一个文本输入和单个写入包，分类候选不自动写入。验证 RED。
- [x] 在 `model.js`、`workbench.js`、`ai.js`、`index.html`、`workflows.css` 接通表现，不引入新角色、来源或真实 LLM，不改变 Core 的归属，不把材料摘要或域说明解释为权限与新依赖。
- [x] 执行新增场景与既有回归。

## 3. 设计同步与验收

- [x] 合并客户评审稿到 `docs/03-detailed-design/README.md`；原 28 份文档移入 `docs/07-engineering`，更新入口与交叉链接，保留研发契约和验收资料。
- [x] 对齐原型 README、阶段门禁、逐页补充、治理、跨域、AI、接口、DDL 与制品清单；P1 使用真实的 `based_on_release_id`，运行集合不是比较基线。未执行迁移、未实现生产 API。
- [x] 复查并修正两处问题：切换快照取消画布未完成连线；必需关系已删除时，门禁能定位基线的只读定义。两条场景先失败再通过。
- [x] 检查评审截图与文档引用；53 份 Markdown、294 个本地链接、9 个锚点和 38 个 JSON 示例通过校验。
- [x] 23 项 Node 测试、脚本语法检查、Chrome 和 Edge 烟测及 9 条场景通过（含 320–1920px 布局）。未跑 Firefox / WebKit、生产构建或现场联调；本次无提交、推送或部署。
