# portal-web

OntoCore Studio 门户。工程骨架来自 Vue Vben Admin 5.x monorepo（`web-antd`），页面信息架构仍以 OntoCore 七菜单为准。

参考来源是本机 `app-builder/codes/web` 的工程结构与依赖约定。本仓库只复用脚手架，不引入其中的租户、App、Mock 登录或业务页面。

## 环境

- Node.js `^22.18.0 || ^24.12.0`
- pnpm `>=11`（本仓库 `packageManager` 为 `pnpm@11.16.0`）。根脚本会再调用 `pnpm --filter`，因此 PATH 上的 `pnpm` 必须是 11，不能只靠一次性的 `npx pnpm@11.16.0`。全局版本不足时，先把 pnpm 11 放到 PATH，再执行下面的命令。

## 启动

内核默认不连接数据库。本地联调需先准备已迁移的库，并显式设置 `ONTOCORE_DATABASE_URL`，再启动 kernel 与门户：

```powershell
cd apps/ontology-kernel
py -3.12 -m uvicorn app.main:app --host 127.0.0.1 --port 8787 --reload
```

```powershell
cd apps/portal-web
pnpm install
pnpm dev
```

打开 http://127.0.0.1:5177/ 。未登录进入 `/#/login`。`GET /api/v1/spaces` 需要 Bearer 令牌。开发服务器把 `/api`、`/health` 和 `/mcp` 代理到 `127.0.0.1:8787`。

常用命令：

```powershell
pnpm build
pnpm typecheck
pnpm lint
pnpm --filter @vben/web-antd test:browser
```

浏览器回归默认跳过。仅当本机已启动内核与门户，并设置 `ONTOCORE_E2E_USERNAME`、`ONTOCORE_E2E_PASSWORD` 时才执行；口令不写入仓库。隔离回归也可从内核目录执行 `ONTOCORE_RUN_PG_TESTS=1 py -3.12 -m pytest -q -s tests/integration/studio_browser.py`，由测试自行拉起临时库、内核和门户。

## 当前范围

1. 本地登录、七个菜单、概览包摘要
2. 本体模型：树、四页签检视器、新建业务域、新建对象/属性预览确认、关系基数预览、撤销上次确认
3. 关系画布：AntV X6 圆点与基数连线，连线建关系和改基数先预览再确认，拖动后写布局，可撤销上次确认
4. 草稿 / 发布版切换；当前内核 `mode=release` 仍返回尚未提供，页面不写草稿
5. 版本与发布：联合校验分项结果、发布集合、激活与回退；发布不等于激活
6. 业务验证：显示当前集合与场景，按完整单号精确查询，开放描述可走相似检索，并用追踪号回读证据或跳到审计；切场景清空结果。完整单号不会改走相似检索。OA 离线样例可沿申请人查看组织，不进入线上集合
7. AI 建模：可选目标包、新建业务域并保留材料；未配置网关时生成失败，不提供假候选。采纳只生成预览，确认后才入稿
8. 操作审计：按追踪号查询业务动作、治理操作和读证据；概览展示待办并可跳转

后续前端页面、路由、请求和布局都在 `apps/web-antd` 内按这套 Vben 脚手架继续开发。
