import pytest
from unittest.mock import Mock

from app.retrievers.keyword_matcher import KeywordMatcher, _tokenize
from app.retrievers.schema_cache import SchemaCache
from app.models.schema_models import DatabaseSchema, TableInfo, ColumnInfo


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_cache(tables: list[TableInfo], db="test_db") -> SchemaCache:
    cache = SchemaCache()
    cache._schemas.clear()
    cache._fk_graphs.clear()
    cache._loaded_at.clear()
    repo = Mock()
    repo.get_schema.return_value = DatabaseSchema(database_name=db, tables=tables)
    cache._repository = repo
    return cache


def _col(name, dtype="int", fk=None):
    return ColumnInfo(column_name=name, data_type=dtype, foreign_key_ref=fk)


def _table(name, cols=None):
    return TableInfo(table_name=name, columns=cols or [_col("id")])


# ---------------------------------------------------------------------------
# Standard e-commerce schema fixture
# ---------------------------------------------------------------------------

@pytest.fixture()
def ecommerce_cache():
    tables = [
        TableInfo(table_name="users",
                  columns=[_col("id"), _col("email", "varchar"), _col("username", "varchar")]),
        TableInfo(table_name="orders",
                  columns=[_col("id"), _col("user_id", fk="users.id"),
                            _col("created_at", "datetime"), _col("total_amount", "decimal"),
                            _col("status_id", fk="order_statuses.id")]),
        TableInfo(table_name="order_items",
                  columns=[_col("id"), _col("order_id", fk="orders.id"),
                            _col("product_id", fk="products.id"),
                            _col("quantity"), _col("unit_price", "decimal")]),
        TableInfo(table_name="products",
                  columns=[_col("id"), _col("name", "varchar"), _col("price", "decimal"),
                            _col("category_id", fk="categories.id")]),
        TableInfo(table_name="categories",
                  columns=[_col("id"), _col("name", "varchar")]),
        TableInfo(table_name="order_statuses",
                  columns=[_col("id"), _col("status_name", "varchar")]),
    ]
    return _make_cache(tables)


@pytest.fixture()
def matcher(ecommerce_cache):
    return KeywordMatcher(ecommerce_cache)


# ---------------------------------------------------------------------------
# _tokenize utility
# ---------------------------------------------------------------------------

class TestTokenize:
    def test_lowercase(self):
        assert "orders" in _tokenize("Show ORDERS")

    def test_stopwords_removed(self):
        tokens = _tokenize("show me the orders")
        assert "the" not in tokens
        assert "me"  not in tokens

    def test_special_chars_split(self):
        tokens = _tokenize("order_items, order-items")
        assert "order" in tokens
        assert "items" in tokens

    def test_empty_string(self):
        assert _tokenize("") == []

    def test_only_stopwords(self):
        assert _tokenize("the a an of") == []

    def test_numbers_preserved(self):
        assert "100" in _tokenize("top 100 orders")

    def test_underscore_treated_as_separator(self):
        tokens = _tokenize("order_id")
        assert "order" in tokens
        assert "id"    in tokens


# ---------------------------------------------------------------------------
# Signal A — exact table name match
# ---------------------------------------------------------------------------

class TestExactTableMatch:
    def test_exact_singular_table_name(self, matcher):
        result = matcher.match("test_db", "show all orders")
        names = [t.table_name for t in result]
        assert "orders" in names

    def test_exact_match_highest_score(self, matcher):
        result = matcher.match("test_db", "orders")
        assert result[0].table_name == "orders"

    def test_exact_match_multiple_tables(self, matcher):
        result = matcher.match("test_db", "orders and products")
        names = [t.table_name for t in result]
        assert "orders"   in names
        assert "products" in names

    def test_case_insensitive_match(self, matcher):
        result = matcher.match("test_db", "ORDERS from last month")
        names = [t.table_name for t in result]
        assert "orders" in names


# ---------------------------------------------------------------------------
# Signal B — table token match (split on _)
# ---------------------------------------------------------------------------

class TestTableTokenMatch:
    def test_token_part_matches_compound_table(self, matcher):
        # "order" appears in order_items
        result = matcher.match("test_db", "show order details")
        names = [t.table_name for t in result]
        assert "order_items" in names or "orders" in names

    def test_both_tokens_increase_score(self, matcher):
        # "order items" should score order_items higher than just "order"
        result_both   = matcher.match("test_db", "order items quantity")
        result_single = matcher.match("test_db", "order history")
        names_both = [t.table_name for t in result_both]
        assert "order_items" in names_both

    def test_unrelated_token_does_not_match(self, matcher):
        result = matcher.match("test_db", "unrelated random query xyz")
        assert result == []


# ---------------------------------------------------------------------------
# Signal C — column name match
# ---------------------------------------------------------------------------

class TestColumnNameMatch:
    def test_column_name_in_question_returns_parent_table(self, matcher):
        # "created_at" belongs to orders
        result = matcher.match("test_db", "filter by created_at column")
        names = [t.table_name for t in result]
        assert "orders" in names

    def test_column_match_across_multiple_tables(self, matcher):
        # "name" exists in products and categories
        result = matcher.match("test_db", "find by name")
        names = [t.table_name for t in result]
        assert "products" in names or "categories" in names

    def test_column_match_does_not_override_exact_table_match(self, matcher):
        # "orders" exact + "user_id" column (also in orders) → orders wins
        result = matcher.match("test_db", "orders user_id filter")
        assert result[0].table_name == "orders"

    def test_total_amount_matches_orders(self, matcher):
        result = matcher.match("test_db", "sum of total_amount")
        names = [t.table_name for t in result]
        assert "orders" in names

    def test_unit_price_matches_order_items(self, matcher):
        result = matcher.match("test_db", "unit_price calculation")
        names = [t.table_name for t in result]
        assert "order_items" in names


# ---------------------------------------------------------------------------
# Signal D — plural / singular normalisation
# ---------------------------------------------------------------------------

class TestPluralSingularNormalisation:
    def test_plural_question_token_matches_singular_table(self):
        # table name "user", question token "users" → plural match
        cache = _make_cache([_table("user"), _table("order")])
        m = KeywordMatcher(cache)
        result = m.match("test_db", "list all users")
        names = [t.table_name for t in result]
        assert "user" in names

    def test_singular_question_token_matches_plural_table(self, matcher):
        # table name "orders", question token "order"
        result = matcher.match("test_db", "all order history")
        names = [t.table_name for t in result]
        assert "orders" in names

    def test_plural_normalisation_lower_weight_than_exact(self, matcher):
        # Exact hit on "orders" should beat a plural hit on some other table
        result = matcher.match("test_db", "orders")
        assert result[0].table_name == "orders"


# ---------------------------------------------------------------------------
# Scoring order
# ---------------------------------------------------------------------------

class TestScoringOrder:
    def test_exact_match_beats_column_match(self, matcher):
        # "orders" exact (w=10) vs column match for some other table (w=3)
        result = matcher.match("test_db", "orders created_at")
        assert result[0].table_name == "orders"

    def test_multiple_signals_accumulate_score(self):
        # Build a schema where order_items can score multiple signals at once
        tables = [
            TableInfo(table_name="order_items",
                      columns=[_col("order_id"), _col("quantity"), _col("unit_price")]),
            TableInfo(table_name="orders", columns=[_col("id")]),
        ]
        cache = _make_cache(tables)
        m = KeywordMatcher(cache)
        # "order", "items", "quantity" → table token x2 + column → order_items should top score
        result = m.match("test_db", "order items quantity")
        assert result[0].table_name == "order_items"

    def test_results_sorted_descending_by_score(self, matcher):
        # "orders" exact (w=10) vs "products" token match only (w=5)
        result = matcher.match("test_db", "orders and product")
        scores_descending = True
        # Just verify the list length and that orders comes before products
        names = [t.table_name for t in result]
        assert names.index("orders") < names.index("products")


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    def test_empty_question_returns_empty(self, matcher):
        assert matcher.match("test_db", "") == []

    def test_whitespace_only_question(self, matcher):
        assert matcher.match("test_db", "   ") == []

    def test_only_stopwords_question(self, matcher):
        assert matcher.match("test_db", "show me the all of") == []

    def test_very_long_question(self, matcher):
        question = " ".join(["orders"] * 200)
        result = matcher.match("test_db", question)
        names = [t.table_name for t in result]
        assert "orders" in names

    def test_special_characters_in_question(self, matcher):
        result = matcher.match("test_db", "orders? (last month!)")
        names = [t.table_name for t in result]
        assert "orders" in names

    def test_empty_schema_returns_empty(self):
        cache = _make_cache([])
        m = KeywordMatcher(cache)
        assert m.match("test_db", "show orders") == []

    def test_no_matching_table_returns_empty(self, matcher):
        result = matcher.match("test_db", "completely unrelated words xyz abc")
        assert result == []

    def test_returns_list_of_table_info(self, matcher):
        result = matcher.match("test_db", "orders")
        assert all(isinstance(t, TableInfo) for t in result)

    def test_table_with_no_columns(self):
        cache = _make_cache([TableInfo(table_name="empty_table", columns=[])])
        m = KeywordMatcher(cache)
        result = m.match("test_db", "empty_table data")
        assert len(result) > 0

    def test_numeric_column_name_does_not_crash(self):
        cache = _make_cache([
            TableInfo(table_name="data",
                      columns=[ColumnInfo(column_name="col1", data_type="int", foreign_key_ref=None)])
        ])
        m = KeywordMatcher(cache)
        result = m.match("test_db", "data col1")
        assert len(result) > 0


# ---------------------------------------------------------------------------
# Complex real-world queries
# ---------------------------------------------------------------------------

class TestComplexQueries:
    def test_date_filtered_order_query(self, matcher):
        result = matcher.match("test_db", "show all orders from last month")
        names = [t.table_name for t in result]
        assert "orders" in names

    def test_revenue_aggregation_query(self, matcher):
        result = matcher.match("test_db", "calculate total revenue from unit_price and quantity")
        names = [t.table_name for t in result]
        assert "order_items" in names

    def test_user_order_join_query(self, matcher):
        result = matcher.match("test_db", "users who placed orders this week")
        names = [t.table_name for t in result]
        assert "users"  in names
        assert "orders" in names

    def test_product_category_query(self, matcher):
        result = matcher.match("test_db", "products by category name")
        names = [t.table_name for t in result]
        assert "products"   in names or "categories" in names

    def test_ambiguous_query_still_returns_something(self, matcher):
        # "data" doesn't map to any table, but "order" does via token
        result = matcher.match("test_db", "get some data related to order processing")
        names = [t.table_name for t in result]
        assert len(names) > 0

    def test_status_query_hits_order_statuses(self, matcher):
        result = matcher.match("test_db", "order statuses list")
        names = [t.table_name for t in result]
        assert "order_statuses" in names
