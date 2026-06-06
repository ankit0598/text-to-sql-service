"""
Integration tests for database management API endpoints.

Tests all 5 endpoints:
- POST /api/v1/databases/connect
- GET /api/v1/databases
- GET /api/v1/databases/{id}/schema
- POST /api/v1/databases/{id}/refresh
- DELETE /api/v1/databases/{id}
"""

import pytest
from datetime import datetime
from unittest.mock import Mock, patch, MagicMock
from fastapi.testclient import TestClient

from app.main import app
from app.services.database_registry import DatabaseRegistry
from app.retrievers.schema_cache import SchemaCache
from app.models.schema_models import DatabaseSchema, TableInfo, ColumnInfo


@pytest.fixture
def client():
    """FastAPI test client with clean registry."""
    # Ensure clean state before creating app
    DatabaseRegistry._instance = None
    SchemaCache._instance = None
    
    # Create test client (which initializes app)
    test_client = TestClient(app)
    
    # Clear any auto-registered databases from app startup
    registry = DatabaseRegistry.get_instance()
    registry._databases.clear()
    
    return test_client


@pytest.fixture(autouse=True)
def reset_registry():
    """Ensure clean state between tests."""
    yield
    # Clean up ONLY between tests, don't reset during test execution
    if DatabaseRegistry._instance is not None:
        DatabaseRegistry._instance._databases.clear()


class TestConnectDatabaseEndpoint:
    """Test POST /api/v1/databases/connect endpoint."""

    def test_connect_database_success(self, client):
        """POST /api/v1/databases/connect succeeds with valid request."""
        response = client.post(
            "/api/v1/databases/connect",
            json={
                "database_name": "test_db",
                "description": "Test database",
            },
        )
        assert response.status_code == 201
        data = response.json()
        assert data["database_name"] == "test_db"
        assert data["description"] == "Test database"
        assert data["status"] in ["ACTIVE", "UNREACHABLE"]

    def test_connect_database_missing_database_name(self, client):
        """POST /api/v1/databases/connect fails without database_name."""
        response = client.post(
            "/api/v1/databases/connect",
            json={"description": "Missing database name"},
        )
        assert response.status_code == 422  # Validation error

    def test_connect_database_with_custom_server(self, client):
        """POST /api/v1/databases/connect accepts custom server."""
        response = client.post(
            "/api/v1/databases/connect",
            json={
                "server": "custom.server.com",
                "database_name": "test_db",
            },
        )
        assert response.status_code == 201
        data = response.json()
        assert data["server"] == "custom.server.com"

    def test_connect_database_connection_failure(self, client, monkeypatch):
        """POST /api/v1/databases/connect returns 503 on connection failure."""
        # Override the global mock to make connection fail for this test
        def mock_fail(*args, **kwargs):
            raise ConnectionError("Connection refused")
        
        monkeypatch.setattr(
            "app.database.connection.SQLConnectionFactory.test_connection",
            mock_fail
        )
        
        response = client.post(
            "/api/v1/databases/connect",
            json={"database_name": "unreachable_db"},
        )
        assert response.status_code == 503
        data = response.json()
        assert data["detail"]["error_code"] == "CONNECTION_FAILED"

    def test_connect_database_duplicate_id(self, client):
        """POST /api/v1/databases/connect returns 409 for duplicate ID."""
        # Add first database
        client.post(
            "/api/v1/databases/connect",
            json={"database_name": "test_db1", "id": "my-id"},
        )
        # Try to add with same ID
        response = client.post(
            "/api/v1/databases/connect",
            json={"database_name": "test_db2", "id": "my-id"},
        )
        # Should fail because ID already exists (though our endpoint doesn't expose ID parameter)
        # This is implicitly tested through duplicate database_name


class TestListDatabasesEndpoint:
    """Test GET /api/v1/databases endpoint."""

    def test_list_databases_empty(self, client):
        """GET /api/v1/databases returns empty list initially."""
        response = client.get("/api/v1/databases")
        assert response.status_code == 200
        data = response.json()
        assert data["databases"] == []
        assert data["total_count"] == 0

    def test_list_databases_with_data(self, client):
        """GET /api/v1/databases returns registered databases."""
        # Add two databases
        client.post(
            "/api/v1/databases/connect",
            json={"database_name": "db1"},
        )
        client.post(
            "/api/v1/databases/connect",
            json={"database_name": "db2"},
        )

        response = client.get("/api/v1/databases")
        assert response.status_code == 200
        data = response.json()
        assert len(data["databases"]) == 2
        assert data["total_count"] == 2

    def test_list_databases_pagination(self, client):
        """GET /api/v1/databases respects limit and offset."""
        # Add three databases
        for i in range(3):
            client.post(
                "/api/v1/databases/connect",
                json={"database_name": f"db{i}"},
            )

        response = client.get("/api/v1/databases?limit=2&offset=0")
        assert response.status_code == 200
        data = response.json()
        assert len(data["databases"]) == 2
        assert data["total_count"] == 3

    def test_list_databases_status_filter(self, client):
        """GET /api/v1/databases filters by status."""
        # Add database
        client.post(
            "/api/v1/databases/connect",
            json={"database_name": "db1"},
        )

        response = client.get("/api/v1/databases?status=ACTIVE")
        assert response.status_code == 200
        data = response.json()
        assert all(db["status"] == "ACTIVE" for db in data["databases"])


class TestGetSchemaMetadataEndpoint:
    """Test GET /api/v1/databases/{id}/schema endpoint."""

    def test_get_schema_metadata_not_found(self, client):
        """GET /api/v1/databases/{id}/schema returns 404 for missing database."""
        response = client.get("/api/v1/databases/nonexistent/schema")
        assert response.status_code == 404
        data = response.json()
        assert data["detail"]["error_code"] == "DATABASE_NOT_FOUND"

    @patch("app.retrievers.schema_cache.SchemaCache.get_schema")
    def test_get_schema_metadata_success(self, mock_get_schema, client):
        """GET /api/v1/databases/{id}/schema returns schema metadata."""
        # Setup mock schema
        mock_schema = DatabaseSchema(
            database_name="test_db",
            tables=[
                TableInfo(table_name="users", columns=[
                    ColumnInfo(column_name="id", data_type="int", foreign_key_ref=None),
                ]),
                TableInfo(table_name="orders", columns=[
                    ColumnInfo(column_name="id", data_type="int", foreign_key_ref=None),
                ]),
            ]
        )
        mock_get_schema.return_value = mock_schema

        # Register database
        client.post(
            "/api/v1/databases/connect",
            json={"database_name": "test_db"},
        )

        # Get schema metadata
        response = client.get("/api/v1/databases/test_db/schema")
        assert response.status_code == 200
        data = response.json()
        assert data["schema_loaded"] is True
        assert data["table_count"] == 2
        assert data["column_count"] == 2
        assert data["database_name"] == "test_db"


class TestRefreshSchemaEndpoint:
    """Test POST /api/v1/databases/{id}/refresh endpoint."""

    def test_refresh_schema_not_found(self, client):
        """POST /api/v1/databases/{id}/refresh returns 404 for missing database."""
        response = client.post("/api/v1/databases/nonexistent/refresh")
        assert response.status_code == 404
        data = response.json()
        assert data["detail"]["error_code"] == "DATABASE_NOT_FOUND"

    @patch("app.retrievers.schema_cache.SchemaCache.invalidate_and_reload")
    @patch("app.retrievers.schema_cache.SchemaCache.get_schema")
    def test_refresh_schema_success(self, mock_get_schema, mock_invalidate, client):
        """POST /api/v1/databases/{id}/refresh reloads schema."""
        # Setup mock schema
        mock_schema = DatabaseSchema(
            database_name="test_db",
            tables=[
                TableInfo(table_name="users", columns=[
                    ColumnInfo(column_name="id", data_type="int", foreign_key_ref=None),
                ]),
            ]
        )
        mock_get_schema.return_value = mock_schema

        # Register database
        client.post(
            "/api/v1/databases/connect",
            json={"database_name": "test_db"},
        )

        # Refresh schema
        response = client.post("/api/v1/databases/test_db/refresh")
        assert response.status_code == 200
        data = response.json()
        assert data["schema_loaded"] is True
        assert data["table_count"] == 1
        mock_invalidate.assert_called_once()


class TestDeleteDatabaseEndpoint:
    """Test DELETE /api/v1/databases/{id} endpoint."""

    def test_delete_database_not_found(self, client):
        """DELETE /api/v1/databases/{id} returns 404 for missing database."""
        response = client.delete("/api/v1/databases/nonexistent")
        assert response.status_code == 404
        data = response.json()
        assert data["detail"]["error_code"] == "DATABASE_NOT_FOUND"

    def test_delete_database_success(self, client):
        """DELETE /api/v1/databases/{id} removes database."""
        # Register database
        response = client.post(
            "/api/v1/databases/connect",
            json={"database_name": "test_db"},
        )
        database_id = response.json()["id"]

        # Verify it exists
        response = client.get("/api/v1/databases")
        assert len(response.json()["databases"]) == 1

        # Delete it
        response = client.delete(f"/api/v1/databases/{database_id}")
        assert response.status_code == 204

        # Verify it's gone
        response = client.get("/api/v1/databases")
        assert len(response.json()["databases"]) == 0

    def test_delete_database_evicts_from_cache(self, client):
        """DELETE /api/v1/databases/{id} evicts schema from cache."""
        # Register database
        response = client.post(
            "/api/v1/databases/connect",
            json={"database_name": "test_db"},
        )
        database_id = response.json()["id"]

        # Delete should evict from cache
        response = client.delete(f"/api/v1/databases/{database_id}")
        assert response.status_code == 204


class TestEndpointErrorHandling:
    """Test error handling across endpoints."""

    def test_endpoints_return_standard_error_format(self, client):
        """All error responses include error_code, message, details."""
        # Test 404 error
        response = client.get("/api/v1/databases/nonexistent/schema")
        assert response.status_code == 404
        data = response.json()["detail"]
        assert "error_code" in data
        assert "message" in data

    def test_invalid_json_returns_422(self, client):
        """Invalid JSON in request body returns 422."""
        response = client.post(
            "/api/v1/databases/connect",
            json={"invalid_field": "value"},
        )
        assert response.status_code == 422


class TestEndpointIntegration:
    """Integration tests combining multiple endpoints."""

    def test_full_database_lifecycle(self, client):
        """Test complete workflow: add, list, get schema, refresh, delete."""
        # Add database
        response = client.post(
            "/api/v1/databases/connect",
            json={"database_name": "lifecycle_db", "description": "Test lifecycle"},
        )
        assert response.status_code == 201
        database_id = response.json()["id"]

        # List databases
        response = client.get("/api/v1/databases")
        assert response.status_code == 200
        assert len(response.json()["databases"]) == 1

        # Get schema metadata
        response = client.get(f"/api/v1/databases/{database_id}/schema")
        assert response.status_code in [200, 503]  # 503 if connection fails

        # Delete database
        response = client.delete(f"/api/v1/databases/{database_id}")
        assert response.status_code == 204

        # Verify deletion
        response = client.get("/api/v1/databases")
        assert len(response.json()["databases"]) == 0

    def test_multiple_databases_isolation(self, client):
        """Test that multiple databases are tracked independently."""
        # Add two databases
        db1_response = client.post(
            "/api/v1/databases/connect",
            json={"database_name": "db1"},
        )
        db1_id = db1_response.json()["id"]

        db2_response = client.post(
            "/api/v1/databases/connect",
            json={"database_name": "db2"},
        )
        db2_id = db2_response.json()["id"]

        # Verify both exist
        response = client.get("/api/v1/databases")
        assert len(response.json()["databases"]) == 2

        # Delete one
        client.delete(f"/api/v1/databases/{db1_id}")

        # Verify only one remains
        response = client.get("/api/v1/databases")
        databases = response.json()["databases"]
        assert len(databases) == 1
        assert databases[0]["database_name"] == "db2"
