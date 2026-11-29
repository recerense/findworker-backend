from fastapi import FastAPI

from app.core.config import settings
from app.modules.auth.router import router as auth_router
from app.modules.worker.router import router as worker_router
from app.modules.catalog.router import router as catalog_router
from app.modules.jobs.router import router as jobs_router

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    debug=settings.DEBUG,
)

app.include_router(auth_router)
app.include_router(worker_router, prefix="/api/v1")
app.include_router(catalog_router, prefix="/api/v1")
app.include_router(jobs_router, prefix="/api/v1")

@app.get("/health", tags=["Health"])
def health_check():
    return {
        "status": "healthy",
        "application": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }


@app.get("/", tags=["Root"])
def root():
    return {
        "message": "Welcome to FindWorker API",
        "docs": "/docs",
    }