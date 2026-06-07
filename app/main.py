# Ensure print override is loaded in uvicorn worker subprocess
try:
    from print_override import _print_override
except ImportError:
    pass

import logging
from fastapi import FastAPI
from contextlib import asynccontextmanager

from app.api.v1.routes.sql_routes import router as sql_router
from app.api.v1.routes.database_routes import router as database_router
from app.services.database_registry import DatabaseRegistry
from app.retrievers.schema_cache import SchemaCache
from app.core.config import get_settings

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan context manager.
    Handles startup and shutdown events.
    
    Startup:
    - Auto-registers DEFAULT_DATABASE via DatabaseRegistry (if configured)
    - Validates connection and loads schema into cache
    """
    settings = get_settings()

    # Initialize DatabaseRegistry and auto-register DEFAULT_DATABASE if configured
    # This will validate the connection and warm the schema cache
    if settings.DEFAULT_DATABASE:
        try:
            registry = DatabaseRegistry.get_instance()
            logger.info("[Startup] DatabaseRegistry initialized with DEFAULT_DATABASE")
        except Exception as exc:
            logger.warning(f"[Startup] DatabaseRegistry initialization failed: {exc}")
    else:
        logger.info("[Startup] DEFAULT_DATABASE not set — registry will accept manual registration")

    yield


app = FastAPI(
    title="NL to SQL AI",
    version="1.0.0",
    lifespan=lifespan,
)

# Register route routers
app.include_router(sql_router, prefix="/api/v1")
app.include_router(database_router, prefix="/api/v1")


@app.get("/")
def home():
    return {"message": "Working"}