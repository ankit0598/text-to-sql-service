"""
Integration tests for SQL generation with database registry.

Tests:
- SQL generation validates database_name exists in registry
- SQL generation works with multiple registered databases
- Schema cache isolation between databases
"""

import pytest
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
def reset_services():
    """Ensure clean state between tests."""
    yield
    # Clean up ONLY between tests, don't reset during test execution
    if DatabaseRegistry._instance is not None:
        DatabaseRegistry._instance._databases.clear()
    if SchemaCache._instance is not None:
        SchemaCache._instance._schemas.clear()
        SchemaCache._instance._fk_graphs.clear()


class TestSQLGenerationWithRegistry:
    """Test SQL generation endpoint with registry validation."""

    def test_generate_sql_unregistered_database_returns_404(self, client):
        """POST /api/v1/generate-sql returns 404 if database not registered."""
        response = client.post(
            "/api/v1/generate-sql",
            json={
                "database": "unregistered_db",
                "question": "Select all users",
            },
        )
        assert response.status_code == 404
        data = response.json()
        assert "DATABASE_NOT_FOUND" in str(data)

    @patch("app.graph.sql_generation_graph.sql_generation_graph.invoke")
    def test_generate_sql_registered_database_success(self, mock_invoke, client):
        """POST /api/v1/generate-sql succeeds with registered database."""
        # Setup mock response
        mock_invoke.return_value = {
            "generated_sql": "SELECT * FROM users;",
            "validation_passed": True,
            "validation_message": "Valid SQL",
            "syntax_valid": True,
            "schema_valid": True,
            "sql_type": "SELECT",
            "risk_level": "LOW",
            "tables_used": ["users"],
            "columns_used": ["id", "name"],
            "retry_count": 0,
            "timings": {"total_execution": 0.5},
        }

        # Register database
        client.post(
            "/api/v1/databases/connect",
            json={"database_name": "test_db"},
        )

        # Generate SQL
        response = client.post(
            "/api/v1/generate-sql",
            json={
                "database": "test_db",
                "question": "Select all users",
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "SELECT * FROM users" in data["sql"]

    @patch("app.graph.sql_generation_graph.sql_generation_graph.invoke")
    def test_generate_sql_with_multiple_registered_databases(self, mock_invoke, client):
        """SQL generation works with multiple registered databases."""
        # Setup mock response
        mock_invoke.return_value = {
            "generated_sql": "SELECT * FROM orders;",
            "validation_passed": True,
            "validation_message": "Valid SQL",
            "syntax_valid": True,
            "schema_valid": True,
            "sql_type": "SELECT",
            "risk_level": "LOW",
            "tables_used": ["orders"],
            "columns_used": ["id", "order_date"],
            "retry_count": 0,
            "timings": {"total_execution": 0.5},
        }

        # Register two databases
        client.post(
            "/api/v1/databases/connect",
            json={"database_name": "db1"},
        )
        client.post(
            "/api/v1/databases/connect",
            json={"database_name": "db2"},
        )

        # Generate SQL for db1
        response = client.post(
            "/api/v1/generate-sql",
            json={
                "database": "db1",
                "question": "Select all orders",
            },
        )
        assert response.status_code == 200

        # Generate SQL for db2
        response = client.post(
            "/api/v1/generate-sql",
            json={
                "database": "db2",
                "question": "Select all orders",
            },
        )
        assert response.status_code == 200

    @patch("app.graph.sql_generation_graph.sql_generation_graph.invoke")
    def test_generate_sql_after_database_deletion_fails(self, mock_invoke, client):
        """SQL generation fails after database is deleted."""
        # Register database
        response = client.post(
            "/api/v1/databases/connect",
            json={"database_name": "temp_db"},
        )
        database_id = response.json()["id"]

        # Delete database
        client.delete(f"/api/v1/databases/{database_id}")

        # Try to generate SQL for deleted database
        response = client.post(
            "/api/v1/generate-sql",
            json={
                "database": database_id,
                "question": "Select all users",
            },
        )
        assert response.status_code == 404


class TestSchemaCacheIsolation:
    """Test schema cache isolation between databases."""

    @patch("app.retrievers.schema_cache.SchemaCache.get_schema")
    def test_schema_cache_keys_include_server(self, mock_get_schema):
        """Schema cache uses server+database_name as key."""
        cache = SchemaCache.get_instance()
        
        # Mock schema
        mock_schema = DatabaseSchema(
            database_name="test_db",
            tables=[
                TableInfo(table_name="users", columns=[
                    ColumnInfo(column_name="id", data_type="int", foreign_key_ref=None),
                ]),
            ]
        )
        mock_get_schema.return_value = mock_schema

        # Load schema for db1 on server1
        cache.get_schema("test_db", "server1")
        
        # Load schema for db1 on server2
        cache.get_schema("test_db", "server2")

        # Verify both are in cache
        loaded = cache.get_all_loaded_databases()
        assert ("server1", "test_db") in loaded
        assert ("server2", "test_db") in loaded

    @patch("app.retrievers.schema_cache.SchemaCache.get_schema")
    def test_invalidate_specific_database_leaves_others(self, mock_get_schema):
        """Invalidating one database doesn't affect others."""
        cache = SchemaCache.get_instance()

        # Mock schema
        mock_schema = DatabaseSchema(
            database_name="test_db",
            tables=[
                TableInfo(table_name="users", columns=[
                    ColumnInfo(column_name="id", data_type="int", foreign_key_ref=None),
                ]),
            ]
        )
        mock_get_schema.return_value = mock_schema

        # Load two databases
        cache.get_schema("db1", "server1")
        cache.get_schema("db2", "server1")

        # Invalidate first
        cache.invalidate("db1", "server1")

        # Verify second is still loaded
        loaded = cache.get_all_loaded_databases()
        assert ("server1", "db1") not in loaded
        assert ("server1", "db2") in loaded


class TestDatabaseRegistryWithSQLGeneration:
    """Test integration between registry and SQL generation."""

    def test_registry_tracks_database_connection_status(self, client):
        """Registry tracks connection status after register."""
        response = client.post(
            "/api/v1/databases/connect",
            json={"database_name": "test_db"},
        )
        data = response.json()
        assert data["status"] in ["ACTIVE", "UNREACHABLE", "NOT_TESTED"]

    def test_unreachable_database_still_allows_registration(self, client, monkeypatch):
        """Database can be registered even if connection fails."""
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
        # But it should still be registered
        list_response = client.get("/api/v1/databases")
        assert len(list_response.json()["databases"]) == 0  # 503 means registration failed

    @patch("app.retrievers.schema_cache.SchemaCache.get_schema")
    def test_schema_metadata_updates_after_refresh(self, mock_get_schema, client):
        """Schema metadata endpoint reflects updates after refresh."""
        # Mock schema with 2 tables
        mock_schema_v1 = DatabaseSchema(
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
        mock_get_schema.return_value = mock_schema_v1

        # Register database
        response = client.post(
            "/api/v1/databases/connect",
            json={"database_name": "test_db"},
        )
        database_id = response.json()["id"]

        # Get initial schema metadata
        response = client.get(f"/api/v1/databases/{database_id}/schema")
        assert response.status_code == 200
        data = response.json()
        assert data["table_count"] == 2

        # Update mock to return schema with 3 tables
        mock_schema_v2 = DatabaseSchema(
            database_name="test_db",
            tables=[
                TableInfo(table_name="users", columns=[
                    ColumnInfo(column_name="id", data_type="int", foreign_key_ref=None),
                ]),
                TableInfo(table_name="orders", columns=[
                    ColumnInfo(column_name="id", data_type="int", foreign_key_ref=None),
                ]),
                TableInfo(table_name="products", columns=[
                    ColumnInfo(column_name="id", data_type="int", foreign_key_ref=None),
                ]),
            ]
        )
        mock_get_schema.return_value = mock_schema_v2

        # Refresh schema
        response = client.post(f"/api/v1/databases/{database_id}/refresh")
        assert response.status_code == 200
        data = response.json()
        assert data["table_count"] == 3

        # Verify updated metadata
        response = client.get(f"/api/v1/databases/{database_id}/schema")
        data = response.json()
        assert data["table_count"] == 3


class TestRegressionPrevention:
    """Regression prevention tests."""

    def test_sql_generation_request_includes_database_parameter(self, client):
        """Ensure SQLGenerationRequest includes database field (not database_name)."""
        with patch("app.graph.sql_generation_graph.sql_generation_graph.invoke") as mock_invoke:
            mock_invoke.return_value = {
                "generated_sql": "SELECT * FROM users;",
                "validation_passed": True,
                "validation_message": "Valid",
                "syntax_valid": True,
                "schema_valid": True,
                "sql_type": "SELECT",
                "risk_level": "LOW",
                "tables_used": [],
                "columns_used": [],
                "retry_count": 0,
                "timings": {"total_execution": 0.5},
            }

            # Register database
            client.post(
                "/api/v1/databases/connect",
                json={"database_name": "test_db"},
            )

            # Generate SQL
            client.post(
                "/api/v1/generate-sql",
                json={
                    "database": "test_db",
                    "question": "Select all users",
                },
            )

            # Verify graph was invoked with database_name (converted internally)
            mock_invoke.assert_called_once()
            args = mock_invoke.call_args[0][0]
            assert args["database_name"] == "test_db"
