import logging
import threading
import time
from typing import Optional

from app.models.schema_models import DatabaseSchema, TableInfo
from app.database.schema_repository import SchemaRepository
from app.core.config import get_settings

logger = logging.getLogger(__name__)


class SchemaCache:
    """
    In-memory cache for database schemas and their FK adjacency graphs.
    Lazy-loads on first request per (server, database_name) combination and refreshes after TTL expires.
    Thread-safe for concurrent requests.
    
    Cache keys are formatted as "server:database_name" to support multiple servers.
    """

    _instance: Optional["SchemaCache"] = None
    _instance_lock: threading.Lock = threading.Lock()

    def __new__(cls) -> "SchemaCache":
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
        return cls._instance

    def __init__(self) -> None:
        if self._initialized:
            return
        self._repository = SchemaRepository()
        # dict[cache_key, DatabaseSchema] where cache_key = "server:database_name"
        self._schemas: dict[str, DatabaseSchema] = {}
        # dict[cache_key, dict[table_name_lower, set[related_table_name_lower]]]
        self._fk_graphs: dict[str, dict[str, set[str]]] = {}
        # dict[cache_key, float] — epoch seconds of last load
        self._loaded_at: dict[str, float] = {}
        self._lock = threading.Lock()
        self._initialized = True

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @staticmethod
    def get_instance() -> "SchemaCache":
        """Get or create the singleton instance."""
        return SchemaCache()

    def get_schema(self, database_name: str, server: Optional[str] = None) -> DatabaseSchema:
        """
        Return cached DatabaseSchema, loading or refreshing as needed.
        
        Args:
            database_name: SQL Server database name
            server: SQL Server hostname (defaults to config.SQL_SERVER if omitted)
        
        Returns:
            DatabaseSchema object
        """
        settings = get_settings()
        server = server or settings.SQL_SERVER
        cache_key = self._make_cache_key(server, database_name)
        self._ensure_loaded(cache_key, server, database_name)
        return self._schemas[cache_key]

    def get_fk_graph(self, database_name: str, server: Optional[str] = None) -> dict[str, set[str]]:
        """
        Return bidirectional FK adjacency graph keyed by lower-case table name.
        graph[table] = {related_table, ...}
        
        Args:
            database_name: SQL Server database name
            server: SQL Server hostname (defaults to config.SQL_SERVER if omitted)
        
        Returns:
            FK adjacency graph as dict[str, set[str]]
        """
        settings = get_settings()
        server = server or settings.SQL_SERVER
        cache_key = self._make_cache_key(server, database_name)
        self._ensure_loaded(cache_key, server, database_name)
        return self._fk_graphs[cache_key]

    def invalidate(self, database_name: str, server: Optional[str] = None) -> None:
        """
        Invalidate cached schema for a specific database (mark for reload).
        
        Args:
            database_name: SQL Server database name
            server: SQL Server hostname (defaults to config.SQL_SERVER if omitted)
        """
        settings = get_settings()
        server = server or settings.SQL_SERVER
        cache_key = self._make_cache_key(server, database_name)
        
        with self._lock:
            self._schemas.pop(cache_key, None)
            self._fk_graphs.pop(cache_key, None)
            self._loaded_at.pop(cache_key, None)
            logger.debug(f"[SchemaCache] Invalidated cache for {cache_key}")

    def invalidate_and_reload(self, database_name: str, server: Optional[str] = None) -> None:
        """
        Force a fresh load from the database, discarding cached data.
        
        Args:
            database_name: SQL Server database name
            server: SQL Server hostname (defaults to config.SQL_SERVER if omitted)
        """
        settings = get_settings()
        server = server or settings.SQL_SERVER
        self.invalidate(database_name, server)
        cache_key = self._make_cache_key(server, database_name)
        self._ensure_loaded(cache_key, server, database_name)
        logger.info(f"[SchemaCache] Reloaded schema for {cache_key}")

    def get_all_loaded_databases(self) -> list[tuple[str, str]]:
        """
        Get list of (server, database_name) tuples for all currently cached schemas.
        
        Returns:
            List of (server, database_name) tuples
        """
        with self._lock:
            result = []
            for cache_key in self._schemas.keys():
                server, database_name = self._parse_cache_key(cache_key)
                result.append((server, database_name))
            return result

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _make_cache_key(server: str, database_name: str) -> str:
        """Create a cache key from server and database name."""
        return f"{server}:{database_name}"

    @staticmethod
    def _parse_cache_key(cache_key: str) -> tuple[str, str]:
        """Parse cache key back to (server, database_name)."""
        parts = cache_key.split(":", 1)
        if len(parts) == 2:
            return parts[0], parts[1]
        raise ValueError(f"Invalid cache key format: {cache_key}")

    def _ensure_loaded(self, cache_key: str, server: str, database_name: str) -> None:
        """Load schema if not cached or TTL has expired."""
        settings = get_settings()
        ttl = settings.SCHEMA_CACHE_TTL_SECONDS
        now = time.time()

        with self._lock:
            last_loaded = self._loaded_at.get(cache_key, 0)
            needs_load = (
                cache_key not in self._schemas
                or (now - last_loaded) > ttl
            )

        if needs_load:
            self._load(cache_key, server, database_name)

    def _load(self, cache_key: str, server: str, database_name: str) -> None:
        """Fetch schema from repository and build FK graph."""
        settings = get_settings()
        with self._lock:
            # Double-check inside lock to avoid duplicate loads under concurrency
            now = time.time()
            last_loaded = self._loaded_at.get(cache_key, 0)
            if (
                cache_key in self._schemas
                and (now - last_loaded) <= settings.SCHEMA_CACHE_TTL_SECONDS
            ):
                return

            logger.info(f"[SchemaCache] Loading schema for {cache_key}...")
            schema = self._repository.get_schema(database_name, server)
            graph = self._build_fk_graph(schema)
            self._schemas[cache_key] = schema
            self._fk_graphs[cache_key] = graph
            self._loaded_at[cache_key] = time.time()
            logger.info(
                f"[SchemaCache] Loaded {len(schema.tables)} tables "
                f"for {cache_key}"
            )

    @staticmethod
    def _build_fk_graph(schema: DatabaseSchema) -> dict[str, set[str]]:
        """
        Build a bidirectional FK adjacency graph from schema metadata.

        ColumnInfo.foreign_key_ref has the format "REFERENCED_TABLE.REFERENCED_COLUMN".
        We extract the table part and create edges in both directions so that
        traversal works regardless of which side of the relationship we start from.
        """
        graph: dict[str, set[str]] = {}

        for table in schema.tables:
            src = table.table_name.lower()
            if src not in graph:
                graph[src] = set()

            for col in table.columns:
                if col.foreign_key_ref:
                    # "REFERENCED_TABLE.REFERENCED_COLUMN" -> "referenced_table"
                    ref_table = col.foreign_key_ref.split(".")[0].lower()
                    if ref_table not in graph:
                        graph[ref_table] = set()

                    # Bidirectional edges
                    graph[src].add(ref_table)
                    graph[ref_table].add(src)

        return graph

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_loaded(self, database_name: str) -> None:
        """Load schema if not cached or TTL has expired."""
        ttl = settings.SCHEMA_CACHE_TTL_SECONDS
        now = time.time()

        with self._lock:
            last_loaded = self._loaded_at.get(database_name, 0)
            needs_load = (
                database_name not in self._schemas
                or (now - last_loaded) > ttl
            )

        if needs_load:
            self._load(database_name)

    def _load(self, database_name: str) -> None:
        """Fetch schema from repository and build FK graph."""
        with self._lock:
            # Double-check inside lock to avoid duplicate loads under concurrency
            now = time.time()
            last_loaded = self._loaded_at.get(database_name, 0)
            if (
                database_name in self._schemas
                and (now - last_loaded) <= settings.SCHEMA_CACHE_TTL_SECONDS
            ):
                return

            print(f"[SchemaCache] Loading schema for '{database_name}'...")
            schema = self._repository.get_schema(database_name)
            graph = self._build_fk_graph(schema)

            self._schemas[database_name] = schema
            self._fk_graphs[database_name] = graph
            self._loaded_at[database_name] = time.time()
            print(
                f"[SchemaCache] Loaded {len(schema.tables)} tables "
                f"for '{database_name}'"
            )

    @staticmethod
    def _build_fk_graph(schema: DatabaseSchema) -> dict[str, set[str]]:
        """
        Build a bidirectional FK adjacency graph from schema metadata.

        ColumnInfo.foreign_key_ref has the format "REFERENCED_TABLE.REFERENCED_COLUMN".
        We extract the table part and create edges in both directions so that
        traversal works regardless of which side of the relationship we start from.
        """
        graph: dict[str, set[str]] = {}

        for table in schema.tables:
            src = table.table_name.lower()
            if src not in graph:
                graph[src] = set()

            for col in table.columns:
                if col.foreign_key_ref:
                    # "REFERENCED_TABLE.REFERENCED_COLUMN" -> "referenced_table"
                    ref_table = col.foreign_key_ref.split(".")[0].lower()
                    if ref_table not in graph:
                        graph[ref_table] = set()

                    # Bidirectional edges
                    graph[src].add(ref_table)
                    graph[ref_table].add(src)

        return graph
