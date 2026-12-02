from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers.datasets import router as datasets_router
from app.routers.quality import router as quality_router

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


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}
