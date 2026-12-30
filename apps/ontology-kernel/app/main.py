from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.audit import router as audit_router
from app.api.exchange import router as exchange_router
from app.api.governance import router as governance_router
from app.api.identity import router as identity_router
from app.api.mcp import router as mcp_router
from app.api.modeling import router as modeling_router
from app.api.oa_offline import router as oa_offline_router
from app.api.projections import router as projections_router
from app.api.releases import router as releases_router
from app.api.runtime import router as runtime_router
from app.config import settings

app = FastAPI(title=settings.app_name, version=settings.release_id)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(modeling_router)
app.include_router(audit_router)
app.include_router(exchange_router)
app.include_router(governance_router)
app.include_router(identity_router)
app.include_router(releases_router)
app.include_router(runtime_router)
app.include_router(projections_router)
app.include_router(oa_offline_router)
app.include_router(mcp_router)


@app.get("/health")
def health():
    return {"status": "ok", "app": settings.app_name, "releaseId": settings.release_id}
