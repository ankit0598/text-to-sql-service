import pytest
import time
from unittest.mock import Mock, patch, MagicMock

from app.retrievers.llm_schema_selector import LLMSchemaSelector
from app.retrievers.schema_cache import SchemaCache
from app.models.schema_models import DatabaseSchema, TableInfo, ColumnInfo


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _col(name, dtype="int", fk=None):
    return ColumnInfo(column_name=name, data_type=dtype, foreign_key_ref=fk)


def _table(name, cols=None):
    return TableInfo(table_name=name, columns=cols or [_col("id")])


def _make_cache(tables: list, db="test_db") -> SchemaCache:
    cache = SchemaCache()
    cache._schemas.clear()
    cache._fk_graphs.clear()
    cache._loaded_at.clear()
    repo = Mock()
    repo.get_schema.return_value = DatabaseSchema(database_name=db, tables=tables)
    cache._repository = repo
    return cache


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
def ecommerce_tables():
    return [
        TableInfo(table_name="users",
                  columns=[_col("id"), _col("email", "varchar"), _col("created_at", "datetime")]),
        TableInfo(table_name="orders",
                  columns=[_col("id"), _col("user_id", fk="users.id"),
                            _col("total_amount", "decimal"), _col("created_at", "datetime")]),
        TableInfo(table_name="order_items",
                  columns=[_col("id"), _col("order_id", fk="orders.id"),
                            _col("quantity"), _col("unit_price", "decimal")]),
        TableInfo(table_name="products",
                  columns=[_col("id"), _col("name", "varchar"), _col("price", "decimal")]),
        TableInfo(table_name="categories",
                  columns=[_col("id"), _col("name", "varchar")]),
    ]


@pytest.fixture()
def cache(ecommerce_tables):
    return _make_cache(ecommerce_tables)


@pytest.fixture()
def mock_client():
    return Mock()


@pytest.fixture()
def selector(mock_client):
    s = LLMSchemaSelector()
    s._client = mock_client
    return s


# ---------------------------------------------------------------------------
# _build_prompt
# ---------------------------------------------------------------------------

class TestBuildPrompt:
    def test_prompt_contains_all_table_names(self, ecommerce_tables):
        prompt = LLMSchemaSelector._build_prompt("show orders", ecommerce_tables)
        for t in ecommerce_tables:
            assert t.table_name in prompt

    def test_prompt_contains_all_column_names(self, ecommerce_tables):
        prompt = LLMSchemaSelector._build_prompt("show orders", ecommerce_tables)
        # Sample key columns
        assert "user_id"      in prompt
        assert "total_amount" in prompt
        assert "unit_price"   in prompt

    def test_prompt_contains_question(self, ecommerce_tables):
        question = "what is the total revenue by product?"
        prompt = LLMSchemaSelector._build_prompt(question, ecommerce_tables)
        assert question in prompt

    def test_prompt_contains_instruction(self, ecommerce_tables):
        prompt = LLMSchemaSelector._build_prompt("any question", ecommerce_tables)
        assert "comma-separated" in prompt.lower()

    def test_prompt_uses_only_live_schema(self, ecommerce_tables):
        """No hardcoded business descriptions should appear."""
        prompt = LLMSchemaSelector._build_prompt("show orders", ecommerce_tables)
        # These are from the old hardcoded TABLE_DESCRIPTIONS — should NOT appear
        assert "PRE-CALCULATED" not in prompt.upper()
        assert "CRITICAL" not in prompt

    def test_prompt_for_empty_schema(self):
        prompt = LLMSchemaSelector._build_prompt("any question", [])
        assert "DATABASE TABLES" in prompt
        assert "any question" in prompt

    def test_prompt_table_with_many_columns(self):
        many_cols = [_col(f"col_{i}") for i in range(50)]
        tables = [TableInfo(table_name="wide_table", columns=many_cols)]
        prompt = LLMSchemaSelector._build_prompt("query wide table", tables)
        assert "wide_table" in prompt
        assert "col_0"  in prompt
        assert "col_49" in prompt


# ---------------------------------------------------------------------------
# _parse_response
# ---------------------------------------------------------------------------

class TestParseResponse:
    def setup_method(self):
        tables = [_table("orders"), _table("users"), _table("products")]
        self.lookup = {t.table_name.lower(): t for t in tables}

    def test_basic_comma_separated(self):
        result = LLMSchemaSelector._parse_response("orders, users", self.lookup)
        names = [t.table_name for t in result]
        assert "orders" in names
        assert "users"  in names

    def test_uppercase_llm_response(self):
        result = LLMSchemaSelector._parse_response("ORDERS, USERS", self.lookup)
        names = [t.table_name for t in result]
        assert "orders" in names
        assert "users"  in names

    def test_mixed_case(self):
        result = LLMSchemaSelector._parse_response("Orders, USERS, products", self.lookup)
        assert len(result) == 3

    def test_extra_whitespace(self):
        result = LLMSchemaSelector._parse_response("  orders  ,  users  ", self.lookup)
        assert len(result) == 2

    def test_backtick_quoted_names(self):
        result = LLMSchemaSelector._parse_response("`orders`, `users`", self.lookup)
        names = [t.table_name for t in result]
        assert "orders" in names
        assert "users"  in names

    def test_single_quoted_names(self):
        result = LLMSchemaSelector._parse_response("'orders', 'users'", self.lookup)
        names = [t.table_name for t in result]
        assert "orders" in names

    def test_double_quoted_names(self):
        result = LLMSchemaSelector._parse_response('"orders", "users"', self.lookup)
        names = [t.table_name for t in result]
        assert "orders" in names

    def test_unknown_table_names_ignored(self):
        result = LLMSchemaSelector._parse_response("orders, nonexistent_table, users", self.lookup)
        names = [t.table_name for t in result]
        assert "nonexistent_table" not in names
        assert len(result) == 2

    def test_empty_response_returns_empty_list(self):
        assert LLMSchemaSelector._parse_response("", self.lookup) == []

    def test_none_like_empty_string(self):
        assert LLMSchemaSelector._parse_response("", self.lookup) == []

    def test_duplicate_table_names_deduplicated(self):
        result = LLMSchemaSelector._parse_response("orders, orders, orders", self.lookup)
        assert len(result) == 1

    def test_all_invalid_names_returns_empty(self):
        result = LLMSchemaSelector._parse_response("foo, bar, baz", self.lookup)
        assert result == []

    def test_single_valid_table(self):
        result = LLMSchemaSelector._parse_response("orders", self.lookup)
        assert len(result) == 1
        assert result[0].table_name == "orders"

    def test_returns_table_info_objects(self):
        result = LLMSchemaSelector._parse_response("orders, users", self.lookup)
        assert all(isinstance(t, TableInfo) for t in result)

    def test_all_tables_returned(self):
        result = LLMSchemaSelector._parse_response("orders, users, products", self.lookup)
        assert len(result) == 3

    def test_whitespace_only_entry_ignored(self):
        result = LLMSchemaSelector._parse_response("orders,  , users", self.lookup)
        names = [t.table_name for t in result]
        assert len(names) == 2


# ---------------------------------------------------------------------------
# select() — full flow
# ---------------------------------------------------------------------------

class TestSelect:
    def test_select_calls_llm_with_prompt(self, selector, cache, mock_client):
        mock_client.generate_completion.return_value = "orders, users"
        selector.select("test_db", "show orders", cache)
        mock_client.generate_completion.assert_called_once()
        prompt_arg = mock_client.generate_completion.call_args[0][0]
        assert "orders"     in prompt_arg
        assert "show orders" in prompt_arg

    def test_select_returns_table_info_list(self, selector, cache, mock_client):
        mock_client.generate_completion.return_value = "orders, users"
        result = selector.select("test_db", "show orders", cache)
        assert all(isinstance(t, TableInfo) for t in result)

    def test_select_returns_only_valid_tables(self, selector, cache, mock_client):
        mock_client.generate_completion.return_value = "orders, hallucinated_table"
        result = selector.select("test_db", "show orders", cache)
        names = [t.table_name for t in result]
        assert "hallucinated_table" not in names

    def test_select_handles_llm_exception_gracefully(self, selector, cache, mock_client):
        mock_client.generate_completion.side_effect = Exception("LLM timeout")
        result = selector.select("test_db", "show orders", cache)
        assert result == []

    def test_select_handles_empty_llm_response(self, selector, cache, mock_client):
        mock_client.generate_completion.return_value = ""
        result = selector.select("test_db", "show orders", cache)
        assert result == []

    def test_select_handles_nonsense_llm_response(self, selector, cache, mock_client):
        mock_client.generate_completion.return_value = "I cannot determine the tables"
        result = selector.select("test_db", "show orders", cache)
        assert result == []

    def test_select_handles_all_caps_response(self, selector, cache, mock_client):
        mock_client.generate_completion.return_value = "ORDERS, USERS"
        result = selector.select("test_db", "show orders", cache)
        names = [t.table_name for t in result]
        assert "orders" in names

    def test_select_uses_live_schema_not_hardcoded(self, mock_client):
        """Verify prompt is built from runtime schema, not hardcoded text."""
        tables = [
            TableInfo(table_name="flight_bookings",
                      columns=[_col("id"), _col("passenger_id"), _col("departure_date", "datetime")]),
            TableInfo(table_name="passengers",
                      columns=[_col("id"), _col("name", "varchar")]),
        ]
        custom_cache = _make_cache(tables)
        mock_client.generate_completion.return_value = "flight_bookings"
        s = LLMSchemaSelector()
        s._client = mock_client
        result = s.select("test_db", "flights next week", custom_cache)
        names = [t.table_name for t in result]
        assert "flight_bookings" in names
        # Verify prompt contained custom table
        prompt_arg = mock_client.generate_completion.call_args[0][0]
        assert "flight_bookings" in prompt_arg
        assert "departure_date"  in prompt_arg

    def test_select_with_network_error_returns_empty(self, selector, cache, mock_client):
        mock_client.generate_completion.side_effect = ConnectionError("network error")
        result = selector.select("test_db", "any query", cache)
        assert result == []

    def test_select_called_once_per_invocation(self, selector, cache, mock_client):
        mock_client.generate_completion.return_value = "orders"
        selector.select("test_db", "show orders", cache)
        assert mock_client.generate_completion.call_count == 1
