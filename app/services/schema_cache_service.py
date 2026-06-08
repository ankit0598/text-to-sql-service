# filename: app/services/schema_cache_service.py

"""
Singleton schema cache service for in-memory caching of database schemas.
Provides fast O(1) lookups, table validation, and similarity matching.
"""

import logging
from typing import Dict, List, Optional, Tuple, Any
from app.utils.schema_similarity_matcher import SchemaSimilarityMatcher

logger = logging.getLogger(__name__)


class SchemaCacheService:
    """
    Singleton service for managing cached database schemas.
    
    Cache structure:
    {
        "database_1": {
            "tables": {
                "customers": {
                    "columns": [...],
                    "primary_key": "customer_id",
                    "indexes": [...],
                    "foreign_keys": [...]
                }
            },
            "views": {...},
            "procedures": {...},
            "foreign_key_graph": {...}  # For FK traversal
        }
    }
    """
    
    _instance = None
    _cache: Dict[str, Dict] = {}
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    @classmethod
    def get_instance(cls):
        """Get singleton instance."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance
    
    def store_schema(self, database_id: str, schema_dict: Dict[str, Any]) -> bool:
        """
        Store fetched schema in cache.
        
        Args:
            database_id: Unique database identifier
            schema_dict: Schema from MCP (tables, views, procedures, foreign_keys)
        
        Returns:
            True if cached successfully
        """
        try:
            self._cache[database_id] = schema_dict
            logger.info(f"[CACHE] Stored schema for database: {database_id}")
            return True
        except Exception as e:
            logger.error(f"[CACHE] Failed to store schema for {database_id}: {e}")
            return False
    
    def get_schema(self, database_id: str) -> Optional[Dict]:
        """
        Retrieve cached schema for database.
        
        Args:
            database_id: Unique database identifier
        
        Returns:
            Schema dict or None if not cached
        """
        if database_id not in self._cache:
            logger.warning(f"[CACHE] Schema not found for database: {database_id}")
            return None
        
        return self._cache[database_id]
    
    def clear_cache(self, database_id: str) -> bool:
        """
        Clear cached schema for database.
        Called when database is disconnected.
        
        Args:
            database_id: Unique database identifier
        
        Returns:
            True if cleared successfully
        """
        if database_id in self._cache:
            del self._cache[database_id]
            logger.info(f"[CACHE] Cleared schema for database: {database_id}")
            return True
        
        logger.warning(f"[CACHE] No cached schema to clear for database: {database_id}")
        return False
    
    def table_exists(self, database_id: str, table_name: str) -> bool:
        """
        Check if table exists in cached schema (O(1) lookup).
        
        Args:
            database_id: Unique database identifier
            table_name: Table name to check
        
        Returns:
            True if table exists in cache
        """
        schema = self.get_schema(database_id)
        if not schema or "tables" not in schema:
            return False
        
        table_name_lower = table_name.lower().strip()
        return any(t.lower() == table_name_lower for t in schema["tables"].keys())
    
    def get_all_tables(self, database_id: str) -> List[str]:
        """
        Get list of all table names in cached schema.
        
        Args:
            database_id: Unique database identifier
        
        Returns:
            List of table names or empty list
        """
        schema = self.get_schema(database_id)
        if not schema or "tables" not in schema:
            return []
        
        return list(schema["tables"].keys())
    
    def get_table_schema(self, database_id: str, table_name: str) -> Optional[Dict]:
        """
        Get complete schema for specific table.
        
        Args:
            database_id: Unique database identifier
            table_name: Table name
        
        Returns:
            Table schema dict or None
        """
        schema = self.get_schema(database_id)
        if not schema or "tables" not in schema:
            return None
        
        # Case-insensitive lookup
        for t_name, t_schema in schema["tables"].items():
            if t_name.lower() == table_name.lower():
                return t_schema
        
        return None
    
    def find_similar_tables(self, database_id: str, table_name: str, min_score: float = 0.80) -> List[Tuple[str, float]]:
        """
        Find similar tables using similarity matcher.
        Uses Jaro-Winkler + Cosine similarity.
        
        Args:
            database_id: Unique database identifier
            table_name: User-mentioned table name
            min_score: Minimum similarity score (default: 0.80)
        
        Returns:
            List of (table_name, similarity_score) tuples sorted by score
        """
        all_tables = self.get_all_tables(database_id)
        if not all_tables:
            return []
        
        return SchemaSimilarityMatcher.find_similar_matches(table_name, all_tables, min_score)
    
    def find_best_table_match(self, database_id: str, table_name: str) -> Tuple[Optional[str], float, str]:
        """
        Find best matching table name.
        
        Args:
            database_id: Unique database identifier
            table_name: User-mentioned table name
        
        Returns:
            Tuple of (matched_table_name, score, method)
        """
        all_tables = self.get_all_tables(database_id)
        if not all_tables:
            return None, 0.0, "none"
        
        return SchemaSimilarityMatcher.find_best_match(table_name, all_tables)
    
    def traverse_fk_one_hop(self, database_id: str, table_name: str) -> List[str]:
        """
        Traverse foreign key relationships one hop from given table.
        Returns directly related tables.
        
        Args:
            database_id: Unique database identifier
            table_name: Starting table name
        
        Returns:
            List of related table names (1-hop)
        """
        schema = self.get_schema(database_id)
        if not schema or "foreign_keys" not in schema:
            return []
        
        related_tables = set()
        table_lower = table_name.lower().strip()
        
        for fk in schema["foreign_keys"]:
            # FK format: "table1.column1 -> table2.column2"
            try:
                from_part = fk.split("->")[0].strip()
                to_part = fk.split("->")[1].strip()
                
                from_table = from_part.split(".")[0].lower()
                to_table = to_part.split(".")[0].lower()
                
                # Find outgoing FKs (table → other_table)
                if from_table == table_lower:
                    related_tables.add(to_table)
                
                # Find incoming FKs (other_table → table)
                if to_table == table_lower:
                    related_tables.add(from_table)
            except Exception as e:
                logger.warning(f"[FK_TRAVERSAL] Error parsing FK: {fk}, Error: {e}")
                continue
        
        return list(related_tables)
    
    def validate_tables_exist(self, database_id: str, table_names: List[str]) -> Tuple[List[str], List[str]]:
        """
        Validate which tables exist and which don't.
        
        Args:
            database_id: Unique database identifier
            table_names: List of table names to validate
        
        Returns:
            Tuple of (existing_tables, missing_tables)
        """
        existing = []
        missing = []
        
        for table_name in table_names:
            if self.table_exists(database_id, table_name):
                existing.append(table_name)
            else:
                missing.append(table_name)
        
        return existing, missing
    
    def get_cache_info(self) -> Dict[str, int]:
        """
        Get cache statistics.
        
        Returns:
            Dict with cache info
        """
        return {
            "cached_databases": len(self._cache),
            "total_tables": sum(len(schema.get("tables", {})) for schema in self._cache.values()),
            "database_ids": list(self._cache.keys())
        }
