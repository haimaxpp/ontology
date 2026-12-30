# CLAUDE.md

This file provides guidance when working with the OntoCore repository.

## Workspace boundaries

This repository is `gyx-ontology`. The design baseline lives in `docs/`; the active implementation lives in `apps/`. Start with `README.md` and `apps/README.md`. Use `docs/03-detailed-design/README.md` for the current Studio design and `docs/07-engineering/README.md` for engineering contracts. ADR-005 supersedes the older read-routing policy; ADR-006 supersedes the older Core B requirement.

Before claiming or resuming implementation, follow [AGENTS.md](AGENTS.md) and the repository's active handoff ledger. Write checkpoints during development, not only at session end.

- Do not import colleague ERP catalogs, WorkOrder inheritance, fake metrics, or pretend auth/middleware is connected.
- Secrets stay in local `apps/ontology-kernel/.env`. Do not commit `.env`.
- Earlier `deepseek/` and `project/` trees outside this repository are references only.

## Development commands

Run the backend and frontend in separate terminals, starting each from the repository root. Use the Windows Python 3.12 launcher for the kernel:

```bash
cd apps/ontology-kernel
py -3.12 -m pip install -e ".[dev]"
py -3.12 -m uvicorn app.main:app --host 127.0.0.1 --port 8787 --reload
```

From `apps/ontology-kernel` (no running server or external services required):

```bash
py -3.12 -m pytest -q
```

The kernel's OpenAPI UI is at `http://127.0.0.1:8787/docs`. For the live portal, start the kernel first:

```bash
cd apps/portal-web
pnpm install
pnpm dev
```

The portal is a Vue Vben Admin 5.x monorepo. The runnable app is `apps/portal-web/apps/web-antd`. Subsequent frontend work stays in that scaffold. Vite serves it at `http://127.0.0.1:5177/` by default and proxies `/health` and `/api` to `127.0.0.1:8787`. The monorepo requires pnpm `>=11`; root scripts invoke `pnpm --filter`, so PATH must resolve pnpm 11. To review the high-fidelity prototype, open `docs/04-prototype/index.html` directly in a browser with its sibling `vendor/` intact.

## Architecture

**Implemented today:** `portal-web` is a Vue Vben Admin 5.x / Ant Design Vue shell with local login and the first Studio pages. The FastAPI entry point is `apps/ontology-kernel/app/main.py`. The kernel still does not load production identity from `.env` automatically, and it does not pretend Harness auth is connected.

**P1 design:** OntoCore is the semantic layer above existing business systems and below DeepSeek Harness and other consumers. Core → Domain → Scenario packages extend shared business types; ITSM is the first domain sample, not the product boundary. Structured PostgreSQL metamodel drafts are the editing authority. Portal P1 uses local account login; Harness authentication is deferred until that system is ready.

**Runtime contract:** REST and the planned MCP transport share one Function/Action engine over published capabilities. Keep the five tool names. Functions are read-only. Action preview does not write to the business system; L1 submit requires a server-issued confirmation token.
