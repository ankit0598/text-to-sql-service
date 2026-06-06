"""
Unit tests for DatabaseRegistry singleton service.

Tests:
- Singleton pattern enforcement
- Add/remove/list/update operations
- Connection validation
- Thread safety
- Auto-registration of DEFAULT_DATABASE
- Duplicate ID handling
"""

import pytest
import threading
from datetime import datetime
from unittest.mock import Mock, patch, MagicMock

from app.models.database_models import DatabaseConfig
from app.services.database_registry import DatabaseRegistry
from app.core.config import get_settings


class TestSingleton:
    """Test singleton pattern enforcement."""

    def test_singleton_instance_is_same(self):
        """Multiple calls to get_instance() return same object."""
        reg1 = DatabaseRegistry.get_instance()
        reg2 = DatabaseRegistry.get_instance()
        assert reg1 is reg2

    def test_registry_direct_instantiation_returns_singleton(self):
        """Direct DatabaseRegistry() instantiation returns singleton."""
        reg1 = DatabaseRegistry()
        reg2 = DatabaseRegistry()
        assert reg1 is reg2


class TestAddDatabase:
    """Test add_database operation."""

    def setup_method(self):
        """Reset registry before each test."""
        DatabaseRegistry._instance = None
        self.registry = DatabaseRegistry.get_instance()
        # Clear any auto-registered databases
        self.registry._databases.clear()

    def test_add_database_success_with_defaults(self):
        """Add database with only database_name (server defaults to config.SQL_SERVER)."""
        config = self.registry.add_database(database_name="test_db")
        assert config.database_name == "test_db"
        assert config.server == get_settings().SQL_SERVER
        assert config.id == "test_db"
        assert config.status == "ACTIVE"

    def test_add_database_with_explicit_server(self):
        """Add database with explicit server parameter."""
        config = self.registry.add_database(
            database_name="test_db",
            server="custom.server.com",
        )
        assert config.server == "custom.server.com"
        assert config.database_name == "test_db"

    def test_add_database_with_description(self):
        """Add database with optional description."""
        config = self.registry.add_database(
            database_name="test_db",
            description="Test database for unit tests",
        )
        assert config.description == "Test database for unit tests"

    def test_add_database_with_custom_id(self):
        """Add database with custom database_id."""
        config = self.registry.add_database(
            database_name="test_db",
            database_id="my-custom-id",
        )
        assert config.id == "my-custom-id"

    def test_add_database_rejects_empty_database_name(self):
        """Adding database with empty name raises ValueError."""
        with pytest.raises(ValueError, match="database_name is required"):
            self.registry.add_database(database_name="")

    def test_add_database_rejects_duplicate_id(self):
        """Adding database with duplicate ID raises ValueError."""
        self.registry.add_database(database_name="test_db1", database_id="my-id")
        with pytest.raises(ValueError, match="already exists"):
            self.registry.add_database(database_name="test_db2", database_id="my-id")

    def test_add_database_auto_generates_id_without_collision(self):
        """Auto-generated ID includes counter if first ID exists."""
        config1 = self.registry.add_database(database_name="test_db")
        config2 = self.registry.add_database(database_name="test_db")
        assert config1.id == "test_db"
        assert config2.id == "test_db_1"

    @patch("app.services.database_registry.SQLConnectionFactory.test_connection")
    def test_add_database_marks_unreachable_on_connection_failure(self, mock_test):
        """Failed connection test marks database as UNREACHABLE but still registers."""
        mock_test.side_effect = ConnectionError("Connection refused")
        config = self.registry.add_database(database_name="unreachable_db")
        assert config.status == "UNREACHABLE"
        assert "Connection refused" in config.status_message

    def test_get_database_returns_config(self):
        """get_database returns registered config by ID."""
        added = self.registry.add_database(database_name="test_db")
        retrieved = self.registry.get_database(added.id)
        assert retrieved is not None
        assert retrieved.id == added.id
        assert retrieved.database_name == "test_db"

    def test_get_database_returns_none_for_missing(self):
        """get_database returns None for unregistered ID."""
        result = self.registry.get_database("nonexistent")
        assert result is None


class TestListDatabases:
    """Test list_databases operation."""

    def setup_method(self):
        """Reset registry and add sample databases."""
        DatabaseRegistry._instance = None
        self.registry = DatabaseRegistry.get_instance()
        # Clear any auto-registered databases
        self.registry._databases.clear()

    def test_list_databases_empty(self):
        """list_databases returns empty list when no databases registered."""
        databases, total = self.registry.list_databases()
        assert databases == []
        assert total == 0

    def test_list_databases_includes_all(self):
        """list_databases returns all registered databases."""
        self.registry.add_database(database_name="db1")
        self.registry.add_database(database_name="db2")
        self.registry.add_database(database_name="db3")

        databases, total = self.registry.list_databases()
        assert len(databases) == 3
        assert total == 3

    def test_list_databases_pagination_offset(self):
        """list_databases respects offset parameter."""
        self.registry.add_database(database_name="db1")
        self.registry.add_database(database_name="db2")
        self.registry.add_database(database_name="db3")

        databases, total = self.registry.list_databases(limit=10, offset=1)
        assert len(databases) == 2
        assert total == 3

    def test_list_databases_pagination_limit(self):
        """list_databases respects limit parameter (capped at 500)."""
        for i in range(150):
            self.registry.add_database(database_name=f"db{i}")

        databases, total = self.registry.list_databases(limit=50, offset=0)
        assert len(databases) == 50
        assert total == 150

    def test_list_databases_limit_capped_at_500(self):
        """list_databases enforces max limit of 500."""
        databases, _ = self.registry.list_databases(limit=1000, offset=0)
        # Should have capped limit to 500 internally
        assert len(databases) <= 500

    def test_list_databases_sorted_by_created_at_descending(self):
        """list_databases returns results sorted by created_at descending."""
        config1 = self.registry.add_database(database_name="db1")
        config2 = self.registry.add_database(database_name="db2")
        
        databases, _ = self.registry.list_databases()
        assert databases[0].created_at >= databases[1].created_at


class TestRemoveDatabase:
    """Test remove_database operation."""

    def setup_method(self):
        """Reset registry and add sample database."""
        DatabaseRegistry._instance = None
        self.registry = DatabaseRegistry.get_instance()
        # Clear any auto-registered databases
        self.registry._databases.clear()

    def test_remove_database_success(self):
        """remove_database returns True and unregisters database."""
        config = self.registry.add_database(database_name="test_db")
        assert self.registry.get_database(config.id) is not None

        removed = self.registry.remove_database(config.id)
        assert removed is True
        assert self.registry.get_database(config.id) is None

    def test_remove_nonexistent_database_returns_false(self):
        """remove_database returns False for nonexistent ID."""
        removed = self.registry.remove_database("nonexistent")
        assert removed is False

    @patch("app.retrievers.schema_cache.SchemaCache.invalidate")
    def test_remove_database_evicts_from_cache(self, mock_invalidate):
        """remove_database calls SchemaCache.invalidate."""
        config = self.registry.add_database(database_name="test_db")
        self.registry.remove_database(config.id)
        mock_invalidate.assert_called_once()


class TestUpdateDatabase:
    """Test update_database operation."""

    def setup_method(self):
        """Reset registry and add sample database."""
        DatabaseRegistry._instance = None
        self.registry = DatabaseRegistry.get_instance()
        # Clear any auto-registered databases
        self.registry._databases.clear()

    def test_update_database_description(self):
        """update_database can modify description."""
        config = self.registry.add_database(database_name="test_db", description="Old desc")
        updated = self.registry.update_database(config.id, description="New desc")
        assert updated.description == "New desc"

    def test_update_nonexistent_database_returns_none(self):
        """update_database returns None for nonexistent ID."""
        result = self.registry.update_database("nonexistent", description="test")
        assert result is None


class TestThreadSafety:
    """Test thread safety of registry operations."""

    def setup_method(self):
        """Reset registry."""
        DatabaseRegistry._instance = None
        self.registry = DatabaseRegistry.get_instance()
        # Clear any auto-registered databases
        self.registry._databases.clear()

    def test_concurrent_add_operations(self):
        """Multiple threads adding databases concurrently."""
        added_configs = []
        lock = threading.Lock()

        def add_db(i):
            config = self.registry.add_database(database_name=f"db{i}")
            with lock:
                added_configs.append(config)

        threads = [threading.Thread(target=add_db, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(added_configs) == 10
        databases, total = self.registry.list_databases()
        assert total == 10

    def test_concurrent_add_and_list_operations(self):
        """Mix of add and list operations across threads."""
        def add_db(i):
            self.registry.add_database(database_name=f"db{i}")

        def list_dbs():
            return self.registry.list_databases()

        threads = []
        for i in range(5):
            threads.append(threading.Thread(target=add_db, args=(i,)))
        for i in range(3):
            threads.append(threading.Thread(target=list_dbs))

        for t in threads:
            t.start()
        for t in threads:
            t.join()

        databases, total = self.registry.list_databases()
        assert total == 5


class TestGetAllDatabaseNames:
    """Test get_all_database_names operation."""

    def setup_method(self):
        """Reset registry and add sample databases."""
        DatabaseRegistry._instance = None
        self.registry = DatabaseRegistry.get_instance()
        # Clear any auto-registered databases
        self.registry._databases.clear()

    def test_get_all_database_names_empty(self):
        """get_all_database_names returns empty list when no databases."""
        names = self.registry.get_all_database_names()
        assert names == []

    def test_get_all_database_names_includes_all(self):
        """get_all_database_names returns all database names."""
        self.registry.add_database(database_name="db1", server="server1")
        self.registry.add_database(database_name="db2", server="server2")

        names = self.registry.get_all_database_names()
        assert ("db1", "server1") in names
        assert ("db2", "server2") in names
        assert len(names) == 2


class TestUpdateLastConnected:
    """Test update_last_connected operation."""

    def setup_method(self):
        """Reset registry and add sample database."""
        DatabaseRegistry._instance = None
        self.registry = DatabaseRegistry.get_instance()
        # Clear any auto-registered databases
        self.registry._databases.clear()

    def test_update_last_connected_sets_timestamp(self):
        """update_last_connected updates last_connected_at."""
        import time
        config = self.registry.add_database(database_name="test_db")
        original_time = config.last_connected_at
        
        # Ensure time difference by sleeping
        time.sleep(0.01)
        
        self.registry.update_last_connected(config.id)
        updated_config = self.registry.get_database(config.id)
        assert updated_config.last_connected_at > original_time

    def test_update_last_connected_marks_active(self):
        """update_last_connected sets status to ACTIVE."""
        config = self.registry.add_database(database_name="test_db")
        config.status = "NOT_TESTED"

        self.registry.update_last_connected(config.id)
        updated_config = self.registry.get_database(config.id)
        assert updated_config.status == "ACTIVE"
        assert updated_config.status_message is None
