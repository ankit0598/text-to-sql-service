"""
Database management API endpoints for dynamic database configuration.

Endpoints:
- POST /api/v1/databases/connect - Register new database
- GET /api/v1/databases - List registered databases
- GET /api/v1/databases/{id}/schema - Get schema metadata
- POST /api/v1/databases/{id}/refresh - Refresh schema cache
- DELETE /api/v1/databases/{id} - Unregister database
"""

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
import pyodbc

from app.models.database_models import (
    DatabaseConfigRequest,
    DatabaseConfigResponse,
    DatabaseListResponse,
    SchemaRefreshResponse,
    ErrorResponse,
)
from app.services.database_registry import DatabaseRegistry
from app.retrievers.schema_cache import SchemaCache
from app.core.config import get_settings

logger = logging.getLogger(__name__)

router = APIRouter()

# Instantiate singleton services
registry = DatabaseRegistry.get_instance()
schema_cache = SchemaCache.get_instance()
settings = get_settings()


@router.post(
    "/databases/connect",
    response_model=DatabaseConfigResponse,
    status_code=201,
    summary="Register a new database connection",
    tags=["Database Management"],
)
async def connect_database(
    request: DatabaseConfigRequest,
) -> DatabaseConfigResponse:
    """
    Register a new SQL Server database connection.
    
    The endpoint validates the connection by attempting to connect to the database
    before storing the configuration. If the connection fails, the database is still
    registered but marked as UNREACHABLE.
    
    Args:
        request: DatabaseConfigRequest with server (optional), database_name (required), description (optional)
    
    Returns:
        DatabaseConfigResponse with full configuration and status
    
    Raises:
        HTTPException 400: Invalid request (missing database_name, invalid format)
        HTTPException 409: Database ID already exists
        HTTPException 503: SQL Server unreachable (if connection test fails immediately)
    """
    try:
        config = registry.add_database(
            database_name=request.database_name,
            server=request.server,
            description=request.description,
        )
        logger.info(f"[Database Routes] Registered database: {config.id}")
        return DatabaseConfigResponse(**config.dict())

    except ValueError as e:
        # Invalid request parameters
        logger.warning(f"[Database Routes] Invalid request: {e}")
        raise HTTPException(
            status_code=400,
            detail={"error_code": "INVALID_REQUEST", "message": str(e)},
        )
    except ConnectionError as e:
        # Connection failed - still return 503 but config was stored with UNREACHABLE status
        logger.warning(f"[Database Routes] Connection failed: {e}")
        raise HTTPException(
            status_code=503,
            detail={
                "error_code": "CONNECTION_FAILED",
                "message": "Cannot connect to SQL Server",
                "details": str(e),
            },
        )
    except Exception as e:
        logger.error(f"[Database Routes] Unexpected error: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error_code": "INTERNAL_ERROR", "message": str(e)},
        )


@router.get(
    "/databases",
    response_model=DatabaseListResponse,
    summary="List all registered databases",
    tags=["Database Management"],
)
async def list_databases(
    status: Optional[str] = Query(None, description="Filter by status (ACTIVE, UNREACHABLE, NOT_TESTED)"),
    limit: int = Query(100, ge=1, le=500, description="Max number of results"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
) -> DatabaseListResponse:
    """
    Retrieve all registered database configurations with optional filtering.
    
    Args:
        status: Optional filter by connection status
        limit: Maximum number of results (default 100, max 500)
        offset: Pagination offset (default 0)
    
    Returns:
        DatabaseListResponse with list of configurations and total count
    """
    try:
        databases, total_count = registry.list_databases(
            status_filter=status, limit=limit, offset=offset
        )
        logger.debug(f"[Database Routes] Listed {len(databases)} databases (total={total_count})")
        return DatabaseListResponse(
            databases=[DatabaseConfigResponse(**db.dict()) for db in databases],
            total_count=total_count,
        )
    except Exception as e:
        logger.error(f"[Database Routes] Error listing databases: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error_code": "INTERNAL_ERROR", "message": str(e)},
        )


@router.get(
    "/databases/{database_id}/schema",
    response_model=SchemaRefreshResponse,
    summary="Get schema metadata for a database",
    tags=["Database Management"],
)
async def get_schema_metadata(database_id: str) -> SchemaRefreshResponse:
    """
    Get cached schema metadata for a registered database.
    
    Returns information about whether the schema is cached and table/column counts.
    If schema is not yet loaded, attempts to load it on first call.
    
    Args:
        database_id: Unique database identifier
    
    Returns:
        SchemaRefreshResponse with schema metadata
    
    Raises:
        HTTPException 404: Database not registered
        HTTPException 503: Schema not cached and connection failed
    """
    try:
        # Get database config
        db_config = registry.get_database(database_id)
        if not db_config:
            raise HTTPException(
                status_code=404,
                detail={
                    "error_code": "DATABASE_NOT_FOUND",
                    "message": f"Database '{database_id}' is not registered",
                },
            )

        # Try to get schema from cache (will load if not cached)
        try:
            schema = schema_cache.get_schema(db_config.database_name, db_config.server)
            table_count = len(schema.tables)
            column_count = sum(len(t.columns) for t in schema.tables)
            loaded_at = db_config.last_connected_at

            # Calculate cache expiration time
            ttl = settings.SCHEMA_CACHE_TTL_SECONDS
            from datetime import timedelta, datetime
            cache_expires_at = loaded_at + timedelta(seconds=ttl) if loaded_at else None

            logger.debug(f"[Database Routes] Retrieved schema for {database_id}")
            return SchemaRefreshResponse(
                database_id=database_id,
                database_name=db_config.database_name,
                server=db_config.server,
                schema_loaded=True,
                table_count=table_count,
                column_count=column_count,
                loaded_at=loaded_at,
                cache_expires_at=cache_expires_at,
            )
        except (ConnectionError, pyodbc.Error) as e:
            # Schema not cached and connection failed
            logger.warning(f"[Database Routes] Failed to load schema for {database_id}: {e}")
            raise HTTPException(
                status_code=503,
                detail={
                    "error_code": "SCHEMA_LOAD_FAILED",
                    "message": "Cannot load schema from database",
                    "details": str(e),
                },
            )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[Database Routes] Unexpected error getting schema: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error_code": "INTERNAL_ERROR", "message": str(e)},
        )


@router.post(
    "/databases/{database_id}/refresh",
    response_model=SchemaRefreshResponse,
    summary="Refresh schema cache for a database",
    tags=["Database Management"],
)
async def refresh_schema(database_id: str) -> SchemaRefreshResponse:
    """
    Invalidate cached schema and reload it from the database.
    
    This endpoint forces a fresh fetch of the database schema, discarding any cached data.
    Useful when schema has changed or to verify current schema state.
    
    Args:
        database_id: Unique database identifier
    
    Returns:
        SchemaRefreshResponse with updated schema metadata
    
    Raises:
        HTTPException 404: Database not registered
        HTTPException 503: Cannot connect to database
    """
    try:
        # Get database config
        db_config = registry.get_database(database_id)
        if not db_config:
            raise HTTPException(
                status_code=404,
                detail={
                    "error_code": "DATABASE_NOT_FOUND",
                    "message": f"Database '{database_id}' is not registered",
                },
            )

        # Invalidate and reload schema
        try:
            schema_cache.invalidate_and_reload(db_config.database_name, db_config.server)
            schema = schema_cache.get_schema(db_config.database_name, db_config.server)

            # Update last_connected_at timestamp
            registry.update_last_connected(database_id)
            db_config = registry.get_database(database_id)  # Refresh config

            table_count = len(schema.tables)
            column_count = sum(len(t.columns) for t in schema.tables)
            loaded_at = db_config.last_connected_at

            # Calculate cache expiration time
            ttl = settings.SCHEMA_CACHE_TTL_SECONDS
            from datetime import timedelta
            cache_expires_at = loaded_at + timedelta(seconds=ttl) if loaded_at else None

            logger.info(f"[Database Routes] Refreshed schema for {database_id}")
            return SchemaRefreshResponse(
                database_id=database_id,
                database_name=db_config.database_name,
                server=db_config.server,
                schema_loaded=True,
                table_count=table_count,
                column_count=column_count,
                loaded_at=loaded_at,
                cache_expires_at=cache_expires_at,
            )
        except (ConnectionError, pyodbc.Error) as e:
            logger.warning(f"[Database Routes] Failed to refresh schema for {database_id}: {e}")
            raise HTTPException(
                status_code=503,
                detail={
                    "error_code": "SCHEMA_REFRESH_FAILED",
                    "message": "Cannot connect to database to refresh schema",
                    "details": str(e),
                },
            )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[Database Routes] Unexpected error refreshing schema: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error_code": "INTERNAL_ERROR", "message": str(e)},
        )


@router.delete(
    "/databases/{database_id}",
    status_code=204,
    summary="Unregister and remove a database",
    tags=["Database Management"],
)
async def remove_database(database_id: str) -> None:
    """
    Unregister a database and remove its cached schema.
    
    After deletion, future requests referencing this database will return 404.
    
    Args:
        database_id: Unique database identifier
    
    Raises:
        HTTPException 404: Database not registered
    """
    try:
        removed = registry.remove_database(database_id)
        if not removed:
            raise HTTPException(
                status_code=404,
                detail={
                    "error_code": "DATABASE_NOT_FOUND",
                    "message": f"Database '{database_id}' is not registered",
                },
            )
        logger.info(f"[Database Routes] Removed database: {database_id}")
        return None

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[Database Routes] Unexpected error removing database: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error_code": "INTERNAL_ERROR", "message": str(e)},
        )
