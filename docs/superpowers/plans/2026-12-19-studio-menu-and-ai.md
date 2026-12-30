# Studio 菜单与一键 AI 建模 Implementation Plan

> **For agentic workers:** Use the scoped review and verification steps below. Steps use checkbox syntax for tracking.

**Goal:** 保留核心三页，完善跨域空间、材料到草稿、场景验证、发布与审计评审流程。

**Architecture:** 沿用 `file://` Vue 与不可变样例。候选批次原子合并进同一草稿；包、场景、身份、发布集合各自明确；不改 `apps/` 和固定五个 MCP 工具。

**Tech Stack:** Markdown、Vue 3 Global、本地 CSS/SVG、Node test、Playwright。

- [x] 以 `AI建模助手设计.md` 定义输入、批次、阻断及确认；以门户导航/逐页细设定义现有八页和跨页定位。保持编号目录，不迁移历史材料。
- [x] 在 `tests/ai.test.cjs` 和浏览器流程添加 RED：选中项原子合并、引用依赖、任务重复、写入前无变更、OA 隔离、场景边界、发布确认和审计追踪。
- [x] `ai-plan.js` 负责纯候选计划，`ai.js` 负责候选与材料会话；`workbench.js` 负责空间、场景目录与审计筛选；`studio.js` 仍拥有草稿与发布；`verify.js` 负责样例验证。
- [x] Chrome/Edge 通过 `file://` 冒烟与六组场景；核对关键页截图，执行 14 个 Node 测试与文档链接/JSON 检查。正式模型、Harness、ITSM、外部凭据与存储未联调。
