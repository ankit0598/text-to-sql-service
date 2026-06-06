"""
Database configuration models for dynamic database management endpoints.

Defines Pydantic models for:
- DatabaseConfig: persistent configuration state for a registered database
- DatabaseConfigRequest: request contract for POST /api/v1/databases/connect
- DatabaseConfigResponse: response contract for all GET endpoints
- DatabaseListResponse: paginated list response
- SchemaRefreshResponse: refresh operation response with metadata
"""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field, field_validator


class DatabaseConfig(BaseModel):
    """
    Represents a registered database connection configuration.
    Stored in DatabaseRegistry in-memory registry during application session.
    """

    id: str = Field(
        ...,
        description="Unique identifier for this database config (UUID or snake_case)",
        min_length=1,
        max_length=100,
    )
    database_name: str = Field(
        ...,
        description="SQL Server database name",
        min_length=1,
        max_length=128,
    )
    server: str = Field(
        ...,
        description="SQL Server hostname or IP address",
        min_length=1,
        max_length=256,
    )
    description: str | None = Field(
        None,
        description="Optional user-provided label/description",
        max_length=256,
    )
    status: Literal["ACTIVE", "UNREACHABLE", "NOT_TESTED"] = Field(
        default="NOT_TESTED",
        description="Connection health status",
    )
    status_message: str | None = Field(
        None,
        description="Error message if status is UNREACHABLE",
    )
    created_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="When this database was first registered",
    )
    last_connected_at: datetime | None = Field(
        None,
        description="When schema was last successfully loaded for this database",
    )

    class Config:
        json_schema_extra = {
            "example": {
                "id": "prod-analytics-db",
                "server": "localhost",
                "database_name": "AI_SQL_ASSISTANT",
                "description": "Production analytics database",
                "status": "ACTIVE",
                "created_at": "2026-06-06T10:30:00Z",
                "last_connected_at": "2026-06-06T10:30:05Z",
                "status_message": None,
            }
        }

    @field_validator("id")
    @classmethod
    def validate_id(cls, v: str) -> str:
        """Ensure ID is alphanumeric with hyphens/underscores only."""
        if not all(c.isalnum() or c in "-_" for c in v):
            raise ValueError("ID must be alphanumeric with hyphens or underscores only")
        return v


class DatabaseConfigRequest(BaseModel):
    """
    Request contract for POST /api/v1/databases/connect endpoint.
    Omits auto-generated fields (id, status, timestamps).
    """

    server: str | None = Field(
        None,
        description="SQL Server hostname (defaults to config.SQL_SERVER if omitted)",
        max_length=256,
    )
    database_name: str = Field(
        ...,
        description="SQL Server database name (required)",
        min_length=1,
        max_length=128,
    )
    description: str | None = Field(
        None,
        description="Optional label/description for this database",
        max_length=256,
    )

    class Config:
        json_schema_extra = {
            "example": {
                "server": "localhost",
                "database_name": "AI_SQL_ASSISTANT",
                "description": "Production analytics database",
            }
        }


class DatabaseConfigResponse(DatabaseConfig):
    """
    Response contract for GET endpoints.
    Includes all fields from DatabaseConfig (inherits via Pydantic).
    """

    pass


class DatabaseListResponse(BaseModel):
    """
    Paginated list response for GET /api/v1/databases endpoint.
    """

    databases: list[DatabaseConfigResponse] = Field(
        default_factory=list,
        description="List of registered database configurations",
    )
    total_count: int = Field(
        ...,
        description="Total number of databases in registry (before pagination)",
        ge=0,
    )

    class Config:
        json_schema_extra = {
            "example": {
                "databases": [
                    {
                        "id": "prod-analytics-db",
                        "server": "localhost",
                        "database_name": "AI_SQL_ASSISTANT",
                        "description": "Production analytics database",
                        "status": "ACTIVE",
                        "created_at": "2026-06-06T10:30:00Z",
                        "last_connected_at": "2026-06-06T10:30:05Z",
                        "status_message": None,
                    }
                ],
                "total_count": 1,
            }
        }


class SchemaRefreshResponse(BaseModel):
    """
    Response contract for GET /api/v1/databases/{id}/schema
    and POST /api/v1/databases/{id}/refresh endpoints.
    Returns metadata about the cached schema.
    """

    database_id: str = Field(
        ...,
        description="ID of the database configuration",
    )
    database_name: str = Field(
        ...,
        description="SQL Server database name",
    )
    server: str = Field(
        ...,
        description="SQL Server hostname",
    )
    schema_loaded: bool = Field(
        ...,
        description="Whether schema is currently cached (true) or not yet loaded (false)",
    )
    table_count: int | None = Field(
        None,
        description="Number of tables in schema (null if not loaded)",
        ge=0,
    )
    column_count: int | None = Field(
        None,
        description="Total number of columns across all tables (null if not loaded)",
        ge=0,
    )
    loaded_at: datetime | None = Field(
        None,
        description="When schema was last loaded into cache (null if not loaded)",
    )
    cache_expires_at: datetime | None = Field(
        None,
        description="When this cached schema will expire (null if not loaded)",
    )

    class Config:
        json_schema_extra = {
            "example": {
                "database_id": "prod-analytics-db",
                "database_name": "AI_SQL_ASSISTANT",
                "server": "localhost",
                "schema_loaded": True,
                "table_count": 6,
                "column_count": 45,
                "loaded_at": "2026-06-06T10:30:05Z",
                "cache_expires_at": "2026-06-06T11:30:05Z",
            }
        }


class ErrorResponse(BaseModel):
    """
    Standard error response contract for all error cases.
    """

    error_code: str = Field(
        ...,
        description="Machine-readable error code (e.g., 'DATABASE_NOT_FOUND')",
    )
    message: str = Field(
        ...,
        description="Human-readable error message",
    )
    details: str | None = Field(
        None,
        description="Additional diagnostic details (connection error message, etc.)",
    )

    class Config:
        json_schema_extra = {
            "example": {
                "error_code": "DATABASE_NOT_FOUND",
                "message": "Database 'prod-analytics-db' is not registered",
                "details": None,
            }
        }
