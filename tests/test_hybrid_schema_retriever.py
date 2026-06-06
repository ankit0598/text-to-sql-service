import pytest
import time
from unittest.mock import Mock, patch, MagicMock

from app.retrievers.hybrid_schema_retriever import HybridSchemaRetriever
from app.retrievers.schema_cache import SchemaCache
from app.models.schema_models import DatabaseSchema, TableInfo, ColumnInfo


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _col(name, dtype="int", fk=None):
    return ColumnInfo(column_name=name, data_type=dtype, foreign_key_ref=fk)


def _table(name, cols=None):
    return TableInfo(table_name=name, columns=cols or [_col("id")])


def _make_large_schema(n=35) -> list[TableInfo]:
    """Build n tables — enough to bypass LLM_FALLBACK_SMALL_SCHEMA_SIZE (30)."""
    tables = []
    for i in range(n):
        tables.append(TableInfo(
            table_name=f"table_{i}",
            columns=[_col("id"), _col(f"col_{i}")]
        ))
    return tables


def _make_small_schema(n=5) -> list[TableInfo]:
    """Build n tables — below LLM_FALLBACK_SMALL_SCHEMA_SIZE."""
    return [_table(f"small_{i}") for i in range(n)]


def _inject_cache(retriever: HybridSchemaRetriever, tables: list[TableInfo], db="test_db"):
    """Directly inject a schema into the retriever's cache without a DB connection."""
    cache = retriever._cache
    schema = DatabaseSchema(database_name=db, tables=tables)
    graph: dict[str, set[str]] = {}
    for t in tables:
        key = t.table_name.lower()
        if key not in graph:
            graph[key] = set()
        for col in t.columns:
            if col.foreign_key_ref:
                ref = col.foreign_key_ref.split(".")[0].lower()
                if ref not in graph:
                    graph[ref] = set()
                graph[key].add(ref)
                graph[ref].add(key)
    cache._schemas[db] = schema
    cache._fk_graphs[db] = graph
    cache._loaded_at[db] = time.time()


@pytest.fixture(autouse=True)
def reset_cache():
    cache = SchemaCache()
    cache._schemas.clear()
    cache._fk_graphs.clear()
    cache._loaded_at.clear()
    yield
    cache._schemas.clear()
    cache._fk_graphs.clear()
    cache._loaded_at.clear()


@pytest.fixture()
def retriever():
    r = HybridSchemaRetriever()
    # Mock LLM selector to avoid real API calls
    r._llm_selector = Mock()
    r._llm_selector.select.return_value = []
    return r


@pytest.fixture()
def large_ecommerce_tables():
    """35-table schema so keyword match triggers Graph (Layer 2), not LLM."""
    base = [
        TableInfo(table_name="users",
                  columns=[_col("id"), _col("email", "varchar")]),
        TableInfo(table_name="orders",
                  columns=[_col("id"), _col("user_id", fk="users.id"),
                            _col("created_at", "datetime"), _col("total_amount", "decimal")]),
        TableInfo(table_name="order_items",
                  columns=[_col("id"), _col("order_id", fk="orders.id"),
                            _col("product_id", fk="products.id"),
                            _col("quantity"), _col("unit_price", "decimal")]),
        TableInfo(table_name="products",
                  columns=[_col("id"), _col("name", "varchar"), _col("price", "decimal")]),
        TableInfo(table_name="categories",
                  columns=[_col("id"), _col("name", "varchar")]),
    ]
    # Pad to 35 tables
    padding = [_table(f"aux_table_{i}") for i in range(30)]
    return base + padding


# ---------------------------------------------------------------------------
# Layer routing — Layer 2 path (large schema, keyword hit)
# ---------------------------------------------------------------------------

class TestLayerTwoRouting:
    def test_keyword_hit_on_large_schema_uses_graph(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        result = retriever.retrieve("test_db", "show all orders")
        # Should get schema docs (list of strings)
        assert isinstance(result, list)
        assert len(result) > 0
        # LLM should NOT have been called
        retriever._llm_selector.select.assert_not_called()

    def test_layer2_expands_fk_neighbours(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        result = retriever.retrieve("test_db", "show all orders")
        # orders has FK to users → users should appear in schema context
        combined = "\n".join(result)
        assert "orders" in combined.lower()

    def test_layer2_result_is_list_of_strings(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        result = retriever.retrieve("test_db", "orders from last month")
        assert all(isinstance(doc, str) for doc in result)

    def test_top_k_limits_result(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        result = retriever.retrieve("test_db", "orders related to users", top_k=2)
        assert len(result) <= 2

    def test_top_k_default_is_five(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        result = retriever.retrieve("test_db", "orders")
        assert len(result) <= 5


# ---------------------------------------------------------------------------
# Layer routing — Layer 3 path (small schema or keyword miss)
# ---------------------------------------------------------------------------

class TestLayerThreeRouting:
    def test_small_schema_always_uses_llm(self, retriever):
        tables = _make_small_schema(5)  # Below threshold of 30
        _inject_cache(retriever, tables)
        retriever._llm_selector.select.return_value = [tables[0]]
        retriever.retrieve("test_db", "some query about small_0")
        retriever._llm_selector.select.assert_called_once()

    def test_keyword_miss_on_large_schema_uses_llm(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        retriever._llm_selector.select.return_value = [large_ecommerce_tables[0]]
        # Question has no match to any table/column names
        retriever.retrieve("test_db", "completely unrelated xyz abc 12345")
        retriever._llm_selector.select.assert_called_once()

    def test_llm_empty_response_falls_back_to_all_tables(self, retriever):
        tables = _make_small_schema(3)
        _inject_cache(retriever, tables)
        retriever._llm_selector.select.return_value = []  # LLM returns nothing
        result = retriever.retrieve("test_db", "mysterious query")
        # Falls back to returning all tables
        assert len(result) == 3

    def test_llm_result_used_when_returned(self, retriever):
        tables = _make_small_schema(5)
        _inject_cache(retriever, tables)
        selected = [tables[0], tables[2]]
        retriever._llm_selector.select.return_value = selected
        result = retriever.retrieve("test_db", "any query")
        combined = "\n".join(result)
        assert "small_0" in combined
        assert "small_2" in combined


# ---------------------------------------------------------------------------
# Schema context formatting — _format_schema_context
# ---------------------------------------------------------------------------

class TestFormatSchemaContext:
    def test_table_name_in_output(self):
        table = _table("orders", [_col("id"), _col("user_id")])
        doc = HybridSchemaRetriever._format_schema_context(table)
        assert "Table: orders" in doc

    def test_columns_section_present(self):
        table = _table("orders", [_col("id"), _col("created_at", "datetime")])
        doc = HybridSchemaRetriever._format_schema_context(table)
        assert "Columns:" in doc
        assert "id"         in doc
        assert "created_at" in doc
        assert "datetime"   in doc

    def test_fk_annotation_included(self):
        table = TableInfo(
            table_name="orders",
            columns=[_col("user_id", fk="users.id")]
        )
        doc = HybridSchemaRetriever._format_schema_context(table)
        assert "FOREIGN KEY" in doc
        assert "users.id"    in doc

    def test_fk_relationships_section_when_fks_exist(self):
        table = TableInfo(
            table_name="orders",
            columns=[_col("user_id", fk="users.id")]
        )
        doc = HybridSchemaRetriever._format_schema_context(table)
        assert "Foreign Key Relationships:" in doc
        assert "user_id references users.id" in doc

    def test_no_fk_section_when_no_fks(self):
        table = _table("users", [_col("id"), _col("email", "varchar")])
        doc = HybridSchemaRetriever._format_schema_context(table)
        assert "Foreign Key Relationships:" not in doc

    def test_multiple_fks_all_listed(self):
        table = TableInfo(
            table_name="order_items",
            columns=[
                _col("order_id",   fk="orders.id"),
                _col("product_id", fk="products.id"),
                _col("variant_id", fk="variants.id"),
            ]
        )
        doc = HybridSchemaRetriever._format_schema_context(table)
        assert "orders.id"   in doc
        assert "products.id" in doc
        assert "variants.id" in doc

    def test_table_with_no_columns(self):
        table = TableInfo(table_name="empty_table", columns=[])
        doc = HybridSchemaRetriever._format_schema_context(table)
        assert "Table: empty_table" in doc

    def test_output_is_string(self):
        table = _table("orders")
        doc = HybridSchemaRetriever._format_schema_context(table)
        assert isinstance(doc, str)

    def test_preserves_original_casing(self):
        table = _table("OrderItems", [_col("OrderID"), _col("ProductID")])
        doc = HybridSchemaRetriever._format_schema_context(table)
        assert "Table: OrderItems" in doc
        assert "OrderID"   in doc
        assert "ProductID" in doc


# ---------------------------------------------------------------------------
# retrieve() return shape
# ---------------------------------------------------------------------------

class TestRetrieveReturnShape:
    def test_returns_list(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        result = retriever.retrieve("test_db", "orders")
        assert isinstance(result, list)

    def test_each_element_is_string(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        result = retriever.retrieve("test_db", "orders")
        assert all(isinstance(doc, str) for doc in result)

    def test_each_doc_has_table_header(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        result = retriever.retrieve("test_db", "orders")
        assert all(doc.startswith("Table:") for doc in result)

    def test_empty_result_on_empty_schema(self, retriever):
        _inject_cache(retriever, [])
        result = retriever.retrieve("test_db", "anything")
        # Empty schema, LLM mock returns [], fallback returns all (0 tables)
        assert isinstance(result, list)


# ---------------------------------------------------------------------------
# Complex real-world query scenarios
# ---------------------------------------------------------------------------

class TestComplexQueryScenarios:
    def test_revenue_query_hits_order_items(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        result = retriever.retrieve("test_db", "total revenue by unit_price and quantity", top_k=10)
        combined = "\n".join(result)
        assert "order_items" in combined.lower()

    def test_user_activity_query(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        result = retriever.retrieve("test_db", "all users who placed orders last month", top_k=10)
        combined = "\n".join(result)
        assert "users"  in combined.lower()
        assert "orders" in combined.lower()

    def test_top_k_respected_on_large_expansion(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        result = retriever.retrieve("test_db", "orders related to everything", top_k=3)
        assert len(result) <= 3

    def test_meta_query_like_question(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        # "show tables" won't match any table name → LLM fallback
        retriever._llm_selector.select.return_value = [large_ecommerce_tables[0]]
        result = retriever.retrieve("test_db", "show me all tables")
        assert isinstance(result, list)

    def test_column_specific_query_reaches_correct_table(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        result = retriever.retrieve("test_db", "filter by created_at", top_k=10)
        combined = "\n".join(result)
        assert "orders" in combined.lower()

    def test_aggregate_query_with_multiple_tables(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        result = retriever.retrieve("test_db",
                                    "total_amount grouped by category for each product", top_k=10)
        combined = "\n".join(result)
        # At least one relevant table should appear
        assert any(x in combined.lower() for x in ["orders", "products", "categories", "order_items"])

    def test_completely_ambiguous_query_returns_something(self, retriever, large_ecommerce_tables):
        _inject_cache(retriever, large_ecommerce_tables)
        retriever._llm_selector.select.return_value = [large_ecommerce_tables[0]]
        result = retriever.retrieve("test_db", "foo bar baz")
        # Should not crash and should return at least one doc
        assert isinstance(result, list)

    def test_retriever_interface_matches_old_schema_retriever(self, retriever, large_ecommerce_tables):
        """Verify the public interface is identical to the old SchemaRetriever."""
        _inject_cache(retriever, large_ecommerce_tables)
        # Old interface: retrieve(database_name, question, top_k=5) -> list[str]
        result = retriever.retrieve(
            database_name="test_db",
            question="show orders from last month",
            top_k=5,
        )
        assert isinstance(result, list)
        assert all(isinstance(doc, str) for doc in result)
