"""
Database registry service for managing dynamic database connections.

Maintains an in-memory registry of DatabaseConfig objects during application session.
Thread-safe singleton pattern with ReentrantLock for concurrent access.
Validates each new registration via connection test before storing.
"""

import threading
import logging
from datetime import datetime
from functools import lru_cache
from typing import Optional

from app.models.database_models import DatabaseConfig
from app.database.connection import SQLConnectionFactory
from app.core.config import get_settings

logger = logging.getLogger(__name__)


class DatabaseRegistry:
    """
    Singleton registry for managing registered database connections.
    
    Responsibilities:
    - Store DatabaseConfig objects in memory
    - Validate new registrations via connection test
    - Provide thread-safe add/remove/list/update operations
    - Auto-register DEFAULT_DATABASE on first instantiation
    - Track connection status and metadata
    """

    _instance: Optional["DatabaseRegistry"] = None
    _lock = threading.RLock()

    def __new__(cls) -> "DatabaseRegistry":
        """Enforce singleton pattern with thread-safe initialization."""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self) -> None:
        """Initialize registry on first instantiation; subsequent calls are no-ops."""
        if self._initialized:
            return

        self._databases: dict[str, DatabaseConfig] = {}
        self._registry_lock = threading.RLock()
        self._initialized = True

        # Auto-register DEFAULT_DATABASE if configured
        settings = get_settings()
        if settings.DEFAULT_DATABASE:
            try:
                default_config = self.add_database(
                    server=settings.SQL_SERVER,
                    database_name=settings.DEFAULT_DATABASE,
                    description="Auto-registered from DEFAULT_DATABASE setting",
                )
                logger.info(
                    f"[DatabaseRegistry] Auto-registered DEFAULT_DATABASE: {default_config.id}"
                )
            except Exception as e:
                logger.warning(
                    f"[DatabaseRegistry] Failed to auto-register DEFAULT_DATABASE: {e}"
                )

    @staticmethod
    def get_instance() -> "DatabaseRegistry":
        """Get or create the singleton instance."""
        return DatabaseRegistry()

    def add_database(
        self,
        database_name: str,
        server: Optional[str] = None,
        description: Optional[str] = None,
        database_id: Optional[str] = None,
    ) -> DatabaseConfig:
        """
        Register a new database connection.
        
        Args:
            database_name: SQL Server database name (required)
            server: SQL Server hostname (defaults to config.SQL_SERVER)
            description: Optional label for this database
            database_id: Optional user-provided ID (auto-generated if omitted)
        
        Returns:
            DatabaseConfig object with status ACTIVE or UNREACHABLE
        
        Raises:
            ValueError: If database_name is empty or ID already exists
            ConnectionError: If connection test fails (config still stored with UNREACHABLE status)
        """
        settings = get_settings()
        server = server or settings.SQL_SERVER

        if not database_name:
            raise ValueError("database_name is required")

        # Generate ID if not provided (use database_name as ID if simple, else UUID)
        if not database_id:
            database_id = database_name.lower().replace(" ", "_")
            counter = 1
            original_id = database_id
            with self._registry_lock:
                while database_id in self._databases:
                    database_id = f"{original_id}_{counter}"
                    counter += 1

        # Check for duplicate ID
        with self._registry_lock:
            if database_id in self._databases:
                raise ValueError(f"Database ID '{database_id}' already exists")

        # Test connection
        status = "ACTIVE"
        status_message = None
        try:
            logger.debug(f"[DatabaseRegistry] Testing connection to {server}.{database_name}...")
            self._test_connection(server, database_name)
            logger.info(f"[DatabaseRegistry] Connection test passed for {database_id}")
        except ConnectionError as e:
            status = "UNREACHABLE"
            status_message = str(e)
            logger.warning(f"[DatabaseRegistry] Connection test failed for {database_id}: {e}")

        # Create and store config
        config = DatabaseConfig(
            id=database_id,
            database_name=database_name,
            server=server,
            description=description,
            status=status,
            status_message=status_message,
            created_at=datetime.utcnow(),
            last_connected_at=datetime.utcnow() if status == "ACTIVE" else None,
        )

        with self._registry_lock:
            self._databases[database_id] = config
            logger.info(f"[DatabaseRegistry] Registered database: {database_id} (status={status})")

        return config

    def get_database(self, database_id: str) -> Optional[DatabaseConfig]:
        """
        Retrieve a registered database by ID.
        
        Args:
            database_id: Unique database identifier
        
        Returns:
            DatabaseConfig object or None if not found
        """
        with self._registry_lock:
            return self._databases.get(database_id)

    def list_databases(
        self, status_filter: Optional[str] = None, limit: int = 100, offset: int = 0
    ) -> tuple[list[DatabaseConfig], int]:
        """
        Retrieve all registered databases with optional filtering.
        
        Args:
            status_filter: Optional filter (ACTIVE, UNREACHABLE, or NOT_TESTED)
            limit: Max number of results (capped at 500)
            offset: Pagination offset
        
        Returns:
            Tuple of (filtered_list, total_count)
        """
        limit = min(limit, 500)

        with self._registry_lock:
            all_dbs = list(self._databases.values())
            total_count = len(all_dbs)

            # Filter by status if specified
            if status_filter:
                all_dbs = [db for db in all_dbs if db.status == status_filter]

            # Sort by created_at descending
            all_dbs.sort(key=lambda db: db.created_at, reverse=True)

            # Apply pagination
            paginated = all_dbs[offset : offset + limit]

        return paginated, total_count

    def remove_database(self, database_id: str) -> bool:
        """
        Unregister a database and evict from SchemaCache.
        
        Args:
            database_id: Unique database identifier
        
        Returns:
            True if removed, False if not found
        """
        with self._registry_lock:
            if database_id not in self._databases:
                return False

            removed = self._databases.pop(database_id)
            logger.info(f"[DatabaseRegistry] Removed database: {database_id}")

        # Evict from SchemaCache
        try:
            from app.retrievers.schema_cache import SchemaCache

            cache = SchemaCache.get_instance()
            cache.invalidate(removed.database_name, removed.server)
            logger.debug(f"[DatabaseRegistry] Evicted {database_id} from SchemaCache")
        except Exception as e:
            logger.warning(f"[DatabaseRegistry] Failed to evict {database_id} from cache: {e}")

        return True

    def update_database(
        self, database_id: str, description: Optional[str] = None, **kwargs
    ) -> Optional[DatabaseConfig]:
        """
        Update database configuration (currently only supports description).
        
        Args:
            database_id: Unique database identifier
            description: New description (optional)
        
        Returns:
            Updated DatabaseConfig or None if not found
        """
        with self._registry_lock:
            config = self._databases.get(database_id)
            if not config:
                return None

            if description is not None:
                config.description = description

            logger.debug(f"[DatabaseRegistry] Updated database: {database_id}")
            return config

    def get_all_database_names(self) -> list[tuple[str, str]]:
        """
        Get list of (database_name, server) tuples for all registered databases.
        
        Returns:
            List of (database_name, server) tuples
        """
        with self._registry_lock:
            return [(db.database_name, db.server) for db in self._databases.values()]

    def _test_connection(self, server: str, database_name: str) -> bool:
        """
        Test SQL Server connection without storing credentials.
        
        Args:
            server: SQL Server hostname
            database_name: Database name
        
        Returns:
            True if connection successful
        
        Raises:
            ConnectionError: If connection fails
        """
        try:
            factory = SQLConnectionFactory()
            factory.test_connection(server, database_name)
            return True
        except Exception as e:
            raise ConnectionError(f"Connection test failed: {str(e)}") from e

    def update_last_connected(self, database_id: str) -> None:
        """
        Update last_connected_at timestamp for a database.
        Called after successful schema load.
        """
        with self._registry_lock:
            if database_id in self._databases:
                self._databases[database_id].last_connected_at = datetime.utcnow()
                self._databases[database_id].status = "ACTIVE"
                self._databases[database_id].status_message = None
