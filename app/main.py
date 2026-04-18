from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.middleware import LoggingMiddleware, RateLimitMiddleware
from app.db.init_db import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    if not getattr(app.state, "skip_init_db", False):
        init_db()
    yield


def create_app(skip_init_db: bool = False) -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )
    app.state.skip_init_db = skip_init_db
    app.add_middleware(LoggingMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()
