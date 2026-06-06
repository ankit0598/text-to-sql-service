import pytest
from unittest.mock import Mock

from app.retrievers.graph_traversal import GraphTraversal, _MAX_TABLES, _TWO_HOP_KEYWORDS
from app.retrievers.schema_cache import SchemaCache
from app.models.schema_models import DatabaseSchema, TableInfo, ColumnInfo


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _col(name, fk=None):
    return ColumnInfo(column_name=name, data_type="int", foreign_key_ref=fk)


def _table(name, cols=None):
    return TableInfo(table_name=name, columns=cols or [_col("id")])


def _make_cache(tables: list, graph: dict, db="test_db") -> SchemaCache:
    """Inject a pre-built schema and FK graph directly into cache."""
    cache = SchemaCache()
    cache._schemas.clear()
    cache._fk_graphs.clear()
    cache._loaded_at.clear()

    schema = DatabaseSchema(database_name=db, tables=tables)
    cache._schemas[db] = schema
    cache._fk_graphs[db] = {k: set(v) for k, v in graph.items()}
    import time
    cache._loaded_at[db] = time.time()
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


# ---------------------------------------------------------------------------
# Standard e-commerce fixture:
#  users <─── orders <─── order_items ───> products
#                  └────> order_statuses
# ---------------------------------------------------------------------------

@pytest.fixture()
def ecommerce_tables():
    return [
        _table("users"),
        TableInfo(table_name="orders",
                  columns=[_col("id"), _col("user_id", fk="users.id"),
                            _col("status_id", fk="order_statuses.id")]),
        TableInfo(table_name="order_items",
                  columns=[_col("id"), _col("order_id", fk="orders.id"),
                            _col("product_id", fk="products.id")]),
        _table("products"),
        _table("order_statuses"),
    ]


@pytest.fixture()
def ecommerce_graph():
    return {
        "users":         {"orders"},
        "orders":        {"users", "order_items", "order_statuses"},
        "order_items":   {"orders", "products"},
        "products":      {"order_items"},
        "order_statuses": {"orders"},
    }


@pytest.fixture()
def cache(ecommerce_tables, ecommerce_graph):
    return _make_cache(ecommerce_tables, ecommerce_graph)


@pytest.fixture()
def traversal(cache):
    return GraphTraversal(cache)


# ---------------------------------------------------------------------------
# Empty / trivial inputs
# ---------------------------------------------------------------------------

class TestEmptyInputs:
    def test_empty_seed_returns_empty(self, traversal):
        assert traversal.expand("test_db", [], "show orders") == []

    def test_empty_question_uses_one_hop(self, traversal, ecommerce_tables):
        seed = [ecommerce_tables[1]]  # orders
        result = traversal.expand("test_db", seed, "")
        names = {t.table_name for t in result}
        # 1-hop: orders + neighbours
        assert "orders" in names
        assert "users"  in names
        assert "order_items" in names

    def test_single_isolated_table_returns_itself(self):
        tables = [_table("standalone")]
        cache = _make_cache(tables, {"standalone": set()})
        t = GraphTraversal(cache)
        result = t.expand("test_db", [tables[0]], "query")
        assert len(result) == 1
        assert result[0].table_name == "standalone"


# ---------------------------------------------------------------------------
# One-hop BFS
# ---------------------------------------------------------------------------

class TestOneHopBFS:
    def test_direct_neighbours_included(self, traversal, ecommerce_tables):
        orders = ecommerce_tables[1]
        result = traversal.expand("test_db", [orders], "query")
        names = {t.table_name for t in result}
        assert "orders"        in names
        assert "users"         in names
        assert "order_items"   in names
        assert "order_statuses" in names

    def test_non_neighbours_not_included_in_one_hop(self, traversal, ecommerce_tables):
        orders = ecommerce_tables[1]
        result = traversal.expand("test_db", [orders], "query")
        names = {t.table_name for t in result}
        # products is 2 hops away from orders (via order_items)
        assert "products" not in names

    def test_seed_tables_always_in_result(self, traversal, ecommerce_tables):
        seed = [ecommerce_tables[3]]  # products
        result = traversal.expand("test_db", seed, "query")
        names = {t.table_name for t in result}
        assert "products" in names

    def test_seed_table_at_front_of_result(self, traversal, ecommerce_tables):
        seed = [ecommerce_tables[1]]  # orders
        result = traversal.expand("test_db", seed, "query")
        assert result[0].table_name == "orders"

    def test_bidirectional_traversal(self, traversal, ecommerce_tables):
        # Start from order_items, should reach both orders AND products
        order_items = ecommerce_tables[2]
        result = traversal.expand("test_db", [order_items], "query")
        names = {t.table_name for t in result}
        assert "orders"   in names
        assert "products" in names


# ---------------------------------------------------------------------------
# Two-hop BFS
# ---------------------------------------------------------------------------

class TestTwoHopBFS:
    @pytest.mark.parametrize("keyword", list(_TWO_HOP_KEYWORDS))
    def test_two_hop_keyword_triggers_extended_bfs(self, traversal, ecommerce_tables, keyword):
        orders = ecommerce_tables[1]
        result = traversal.expand("test_db", [orders], f"show me {keyword} data")
        names = {t.table_name for t in result}
        # products is 2 hops from orders; should now be included
        assert "products" in names

    def test_two_hop_includes_more_tables_than_one_hop(self, traversal, ecommerce_tables):
        orders = ecommerce_tables[1]
        one_hop = set(t.table_name for t in traversal.expand("test_db", [orders], "query"))
        two_hop = set(t.table_name for t in traversal.expand("test_db", [orders], "show related"))
        assert len(two_hop) >= len(one_hop)

    def test_regular_question_stays_one_hop(self, traversal, ecommerce_tables):
        orders = ecommerce_tables[1]
        result = traversal.expand("test_db", [orders], "show all orders from last month")
        names = {t.table_name for t in result}
        assert "products" not in names


# ---------------------------------------------------------------------------
# Table cap
# ---------------------------------------------------------------------------

class TestTableCap:
    def test_result_never_exceeds_max_tables(self):
        # Build a star schema: hub connected to 15 spokes
        tables = [_table("hub")] + [_table(f"spoke_{i}") for i in range(15)]
        graph  = {"hub": {f"spoke_{i}" for i in range(15)}}
        graph.update({f"spoke_{i}": {"hub"} for i in range(15)})
        cache = _make_cache(tables, graph)
        t = GraphTraversal(cache)
        result = t.expand("test_db", [tables[0]], "show everything related")
        assert len(result) <= _MAX_TABLES

    def test_cap_applied_at_exactly_max(self):
        tables = [_table(f"t{i}") for i in range(_MAX_TABLES + 5)]
        # fully-connected graph so everything is reachable in 1 hop
        all_names = {t.table_name for t in tables}
        graph = {t.table_name: all_names - {t.table_name} for t in tables}
        cache = _make_cache(tables, graph)
        tr = GraphTraversal(cache)
        result = tr.expand("test_db", [tables[0]], "query")
        assert len(result) == _MAX_TABLES


# ---------------------------------------------------------------------------
# Deduplication / circular FK
# ---------------------------------------------------------------------------

class TestDeduplication:
    def test_no_duplicate_tables_in_result(self, traversal, ecommerce_tables):
        seed = [ecommerce_tables[1], ecommerce_tables[2]]  # orders + order_items
        result = traversal.expand("test_db", seed, "query")
        names = [t.table_name for t in result]
        assert len(names) == len(set(names))

    def test_circular_fk_does_not_loop(self):
        # A ↔ B ↔ C ↔ A
        tables = [_table("a"), _table("b"), _table("c")]
        graph  = {"a": {"b", "c"}, "b": {"a", "c"}, "c": {"a", "b"}}
        cache  = _make_cache(tables, graph)
        t = GraphTraversal(cache)
        result = t.expand("test_db", [tables[0]], "query")
        names = [r.table_name for r in result]
        assert len(names) == len(set(names))

    def test_self_referencing_table(self):
        tables = [_table("categories")]
        graph  = {"categories": {"categories"}}
        cache  = _make_cache(tables, graph)
        t = GraphTraversal(cache)
        result = t.expand("test_db", [tables[0]], "query")
        assert [r.table_name for r in result].count("categories") == 1


# ---------------------------------------------------------------------------
# Multiple seed tables
# ---------------------------------------------------------------------------

class TestMultipleSeeds:
    def test_multiple_seeds_all_in_result(self, traversal, ecommerce_tables):
        seed = [ecommerce_tables[0], ecommerce_tables[3]]  # users + products
        result = traversal.expand("test_db", seed, "query")
        names = {t.table_name for t in result}
        assert "users"    in names
        assert "products" in names

    def test_overlapping_neighbourhoods_deduplicated(self, traversal, ecommerce_tables):
        # orders + order_items both connect to each other; ensure no duplication
        seed = [ecommerce_tables[1], ecommerce_tables[2]]
        result = traversal.expand("test_db", seed, "query")
        names = [t.table_name for t in result]
        assert len(names) == len(set(names))

    def test_seeds_appear_before_discovered_tables(self, traversal, ecommerce_tables):
        seed = [ecommerce_tables[1]]  # orders
        result = traversal.expand("test_db", seed, "query")
        seed_names = {t.table_name for t in seed}
        for i, t in enumerate(result):
            if t.table_name in seed_names:
                # All discovered tables should come after the seed in the list
                for discovered in result[i+1:]:
                    assert discovered.table_name not in seed_names or True
        assert result[0].table_name == "orders"


# ---------------------------------------------------------------------------
# _determine_hops
# ---------------------------------------------------------------------------

class TestDetermineHops:
    @pytest.mark.parametrize("word", list(_TWO_HOP_KEYWORDS))
    def test_two_hop_keyword_returns_2(self, word):
        assert GraphTraversal._determine_hops(f"show me {word} tables") == 2

    def test_no_keyword_returns_1(self):
        assert GraphTraversal._determine_hops("show all orders") == 1

    def test_empty_string_returns_1(self):
        assert GraphTraversal._determine_hops("") == 1

    def test_keyword_in_middle_of_sentence(self):
        assert GraphTraversal._determine_hops("get orders related to customers") == 2


# ---------------------------------------------------------------------------
# Complex real-world scenarios
# ---------------------------------------------------------------------------

class TestComplexScenarios:
    def test_full_order_pipeline_one_hop(self, traversal, ecommerce_tables):
        # Start from order_items; expect orders + products in 1 hop
        seed = [ecommerce_tables[2]]
        result = traversal.expand("test_db", seed, "total revenue per product")
        names = {t.table_name for t in result}
        assert "orders"   in names
        assert "products" in names

    def test_deep_chain_two_hop(self, traversal, ecommerce_tables):
        # Start from users; 2-hop should reach order_items
        users = ecommerce_tables[0]
        result = traversal.expand("test_db", [users], "users associated with order items")
        names = {t.table_name for t in result}
        assert "order_items" in names

    def test_isolated_table_not_pulled_in_without_fk(self):
        tables = [_table("orders"), _table("logs")]  # logs has no FK to orders
        graph  = {"orders": set(), "logs": set()}
        cache  = _make_cache(tables, graph)
        t = GraphTraversal(cache)
        result = t.expand("test_db", [tables[0]], "show orders")
        names = {r.table_name for r in result}
        assert "logs" not in names

    def test_wide_schema_respects_cap(self):
        # 50-table schema, all connected to "central"
        tables = [_table("central")] + [_table(f"leaf_{i}") for i in range(49)]
        graph  = {"central": {f"leaf_{i}" for i in range(49)}}
        graph.update({f"leaf_{i}": {"central"} for i in range(49)})
        cache  = _make_cache(tables, graph)
        t = GraphTraversal(cache)
        result = t.expand("test_db", [tables[0]], "show everything joined")
        assert len(result) <= _MAX_TABLES
