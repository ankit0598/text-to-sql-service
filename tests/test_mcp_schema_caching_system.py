# filename: tests/test_mcp_schema_caching_system.py

"""
Integration tests for MCP SQL Server schema caching system.
Tests the complete flow: cache → validation → similarity matching → callback.
"""

import pytest
from app.services.schema_cache_service import SchemaCacheService
from app.utils.schema_similarity_matcher import SchemaSimilarityMatcher
from app.graph.state import SQLAgentState


class TestSchemaCacheService:
    """Tests for SchemaCacheService singleton and cache operations."""
    
    def test_singleton_instance(self):
        """Test that SchemaCacheService returns same instance."""
        cache1 = SchemaCacheService.get_instance()
        cache2 = SchemaCacheService.get_instance()
        assert cache1 is cache2
    
    def test_store_and_retrieve_schema(self):
        """Test storing and retrieving schema from cache."""
        cache = SchemaCacheService.get_instance()
        
        # Create test schema
        test_db_id = "test_db_1"
        test_schema = {
            "tables": {
                "customers": {
                    "columns": [
                        {"name": "customer_id", "type": "INT"},
                        {"name": "name", "type": "VARCHAR(100)"},
                        {"name": "email", "type": "VARCHAR(100)"}
                    ],
                    "primary_key": "customer_id"
                },
                "orders": {
                    "columns": [
                        {"name": "order_id", "type": "INT"},
                        {"name": "customer_id", "type": "INT"},
                        {"name": "order_date", "type": "DATE"}
                    ]
                }
            },
            "views": ["customer_summary"],
            "procedures": ["sp_process_orders"],
            "foreign_keys": ["orders.customer_id -> customers.customer_id"]
        }
        
        # Store schema
        success = cache.store_schema(test_db_id, test_schema)
        assert success is True
        
        # Retrieve schema
        retrieved = cache.get_schema(test_db_id)
        assert retrieved is not None
        assert "tables" in retrieved
        assert "customers" in retrieved["tables"]
        
        # Cleanup
        cache.clear_cache(test_db_id)
    
    def test_table_exists_direct_match(self):
        """Test table existence check with direct match."""
        cache = SchemaCacheService.get_instance()
        test_db_id = "test_db_2"
        
        test_schema = {
            "tables": {
                "customers": {"columns": []},
                "orders": {"columns": []}
            }
        }
        
        cache.store_schema(test_db_id, test_schema)
        
        # Test direct match
        assert cache.table_exists(test_db_id, "customers") is True
        assert cache.table_exists(test_db_id, "orders") is True
        assert cache.table_exists(test_db_id, "products") is False
        
        # Test case insensitivity
        assert cache.table_exists(test_db_id, "CUSTOMERS") is True
        assert cache.table_exists(test_db_id, "Customers") is True
        
        cache.clear_cache(test_db_id)
    
    def test_validate_tables_exist(self):
        """Test batch table validation."""
        cache = SchemaCacheService.get_instance()
        test_db_id = "test_db_3"
        
        test_schema = {
            "tables": {
                "customers": {"columns": []},
                "orders": {"columns": []},
                "products": {"columns": []}
            }
        }
        
        cache.store_schema(test_db_id, test_schema)
        
        # Validate mixed list
        existing, missing = cache.validate_tables_exist(
            test_db_id,
            ["customers", "orders", "invoices", "shipments"]
        )
        
        assert set(existing) == {"customers", "orders"}
        assert set(missing) == {"invoices", "shipments"}
        
        cache.clear_cache(test_db_id)
    
    def test_traverse_fk_one_hop(self):
        """Test foreign key traversal."""
        cache = SchemaCacheService.get_instance()
        test_db_id = "test_db_4"
        
        test_schema = {
            "tables": {
                "customers": {"columns": []},
                "orders": {"columns": []},
                "order_items": {"columns": []},
                "products": {"columns": []}
            },
            "foreign_keys": [
                "orders.customer_id -> customers.customer_id",
                "order_items.order_id -> orders.order_id",
                "order_items.product_id -> products.product_id"
            ]
        }
        
        cache.store_schema(test_db_id, test_schema)
        
        # From 'orders', should find customers (via FK from) and order_items (via FK to)
        related = cache.traverse_fk_one_hop(test_db_id, "orders")
        assert "customers" in related  # orders -> customers (incoming)
        assert "order_items" in related  # orders <- order_items (outgoing)
        
        cache.clear_cache(test_db_id)
    
    def test_get_all_tables(self):
        """Test getting all table names."""
        cache = SchemaCacheService.get_instance()
        test_db_id = "test_db_5"
        
        test_schema = {
            "tables": {
                "customers": {"columns": []},
                "orders": {"columns": []},
                "products": {"columns": []}
            }
        }
        
        cache.store_schema(test_db_id, test_schema)
        
        tables = cache.get_all_tables(test_db_id)
        assert set(tables) == {"customers", "orders", "products"}
        
        cache.clear_cache(test_db_id)
    
    def test_clear_cache(self):
        """Test cache clearing."""
        cache = SchemaCacheService.get_instance()
        test_db_id = "test_db_6"
        
        test_schema = {"tables": {"test_table": {}}}
        cache.store_schema(test_db_id, test_schema)
        
        # Verify it's cached
        assert cache.get_schema(test_db_id) is not None
        
        # Clear it
        success = cache.clear_cache(test_db_id)
        assert success is True
        
        # Verify it's gone
        assert cache.get_schema(test_db_id) is None


class TestSchemaSimilarityMatcher:
    """Tests for schema similarity matching algorithms."""
    
    def test_jaro_winkler_similarity(self):
        """Test Jaro-Winkler similarity calculation."""
        matcher = SchemaSimilarityMatcher
        
        # Identical strings
        assert matcher.jaro_winkler_similarity("customers", "customers") == 1.0
        
        # Similar strings (prefix match gives boost)
        score = matcher.jaro_winkler_similarity("customer", "customers")
        assert score > 0.8  # Should be fairly high due to prefix
        
        # Very different strings
        score = matcher.jaro_winkler_similarity("xyz", "abc")
        assert score < 0.5
    
    def test_cosine_similarity(self):
        """Test Cosine bigram similarity."""
        matcher = SchemaSimilarityMatcher
        
        # Identical
        assert matcher.cosine_similarity("customers", "customers") == 1.0
        
        # Similar (shared bigrams)
        score = matcher.cosine_similarity("customer", "customers")
        assert score > 0.6
        
        # Very different
        score = matcher.cosine_similarity("xyz", "abc")
        assert score == 0.0
    
    def test_combined_similarity(self):
        """Test combined similarity (weighted average)."""
        matcher = SchemaSimilarityMatcher
        
        # Formula: 0.6 * jaro + 0.4 * cosine
        score = matcher.combined_similarity("customer", "customers")
        assert 0.7 < score < 1.0
    
    def test_find_best_match(self):
        """Test best match finding."""
        matcher = SchemaSimilarityMatcher
        
        available = ["customers", "orders", "products", "customer_address"]
        
        # Should match "customer" to "customers"
        best_name, score, method = matcher.find_best_match("customer", available)
        assert best_name == "customers"
        assert score > 0.8
        
        # Should find "order" -> "orders"
        best_name, score, method = matcher.find_best_match("order", available)
        assert best_name == "orders"
    
    def test_find_similar_matches(self):
        """Test finding all similar matches."""
        matcher = SchemaSimilarityMatcher
        
        available = ["customers", "orders", "products", "xyz123"]
        
        # Should find multiple similar matches for "customer"
        matches = matcher.find_similar_matches("customer", available, min_score=0.7)
        assert len(matches) > 0
        # Should include "customers" (highest score)
        match_names = [m[0] for m in matches]
        assert "customers" in match_names


class TestSQLAgentStateIntegration:
    """Tests for SQLAgentState with MCP caching fields."""
    
    def test_state_initialization(self):
        """Test SQLAgentState initializes with MCP fields."""
        state = SQLAgentState(
            database_name="test_db",
            question="Show top customers"
        )
        
        assert state.schema_source == "hybrid_retriever"
        assert state.schema_cache_hit is False
        assert state.expected_tables == []
        assert state.intent_validation_retries == 0
        assert state.max_intent_retries == 2
    
    def test_state_tracking_validation_result(self):
        """Test state tracks schema validation results."""
        state = SQLAgentState(
            database_name="test_db",
            question="Show orders for customer"
        )
        
        state.expected_tables = ["customers", "orders", "invoices"]
        state.schema_validation_result = {
            "all_found": False,
            "matched_tables": ["customers", "orders"],
            "missing_tables": ["invoices"]
        }
        
        assert not state.schema_validation_result["all_found"]
        assert len(state.schema_validation_result["missing_tables"]) == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
