import logging
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.routers.conversations import router as conversations_router
from app.routers.datasets import router as datasets_router
from app.routers.investigate import router as investigate_router
from app.routers.metrics import router as metrics_router
from app.routers.monitoring import router as monitoring_router
from app.routers.quality import router as quality_router
from app.routers.runs import router as runs_router

logger = logging.getLogger(__name__)
settings = get_settings()

if settings.datamind_fault_injection:
    logger.warning(
        "!!! DEV FAULT INJECTION IS ENABLED: DATAMIND_FAULT_INJECTION=%s !!!",
        settings.datamind_fault_injection,
    )

settings = get_settings()

app = FastAPI(
    title="DataMind AI API",
    version="0.1.0",
    description="Phase 1 Foundation API for DataMind AI",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(datasets_router)
app.include_router(quality_router)
app.include_router(conversations_router)
app.include_router(runs_router)
app.include_router(metrics_router)
app.include_router(investigate_router)
app.include_router(monitoring_router)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={"detail": f"Server error: {exc}"},
    )


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}
