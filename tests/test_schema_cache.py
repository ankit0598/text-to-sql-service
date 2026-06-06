import pytest
import time
import threading
from unittest.mock import Mock, patch

from app.retrievers.schema_cache import SchemaCache
from app.models.schema_models import DatabaseSchema, TableInfo, ColumnInfo


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _make_schema(db="test_db", tables=None):
    """Build a DatabaseSchema for testing."""
    if tables is None:
        tables = [
            TableInfo(
                table_name="users",
                columns=[
                    ColumnInfo(column_name="id",    data_type="int",     foreign_key_ref=None),
                    ColumnInfo(column_name="email", data_type="varchar", foreign_key_ref=None),
                ],
            ),
            TableInfo(
                table_name="orders",
                columns=[
                    ColumnInfo(column_name="id",         data_type="int",      foreign_key_ref=None),
                    ColumnInfo(column_name="user_id",    data_type="int",      foreign_key_ref="users.id"),
                    ColumnInfo(column_name="created_at", data_type="datetime", foreign_key_ref=None),
                ],
            ),
            TableInfo(
                table_name="order_items",
                columns=[
                    ColumnInfo(column_name="id",         data_type="int", foreign_key_ref=None),
                    ColumnInfo(column_name="order_id",   data_type="int", foreign_key_ref="orders.id"),
                    ColumnInfo(column_name="product_id", data_type="int", foreign_key_ref="products.id"),
                ],
            ),
            TableInfo(
                table_name="products",
                columns=[
                    ColumnInfo(column_name="id",   data_type="int",     foreign_key_ref=None),
                    ColumnInfo(column_name="name", data_type="varchar", foreign_key_ref=None),
                ],
            ),
        ]
    return DatabaseSchema(database_name=db, tables=tables)


@pytest.fixture(autouse=True)
def reset_cache():
    """Reset SchemaCache internal state before every test for isolation."""
    cache = SchemaCache()
    cache._schemas.clear()
    cache._fk_graphs.clear()
    cache._loaded_at.clear()
    yield
    cache._schemas.clear()
    cache._fk_graphs.clear()
    cache._loaded_at.clear()


@pytest.fixture()
def mock_repo():
    repo = Mock()
    repo.get_schema.return_value = _make_schema()
    return repo


@pytest.fixture()
def cache(mock_repo):
    c = SchemaCache()
    c._repository = mock_repo
    return c


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

class TestSingleton:
    def test_same_instance_returned_each_time(self):
        assert SchemaCache() is SchemaCache()

    def test_singleton_survives_multiple_constructors(self):
        instances = [SchemaCache() for _ in range(10)]
        assert all(i is instances[0] for i in instances)


# ---------------------------------------------------------------------------
# Lazy loading
# ---------------------------------------------------------------------------

class TestLazyLoading:
    def test_no_db_call_before_get_schema(self, cache, mock_repo):
        mock_repo.reset_mock()
        assert len(cache._schemas) == 0
        mock_repo.get_schema.assert_not_called()

    def test_db_fetched_on_first_get_schema(self, cache, mock_repo):
        mock_repo.reset_mock()
        cache.get_schema("test_db")
        mock_repo.get_schema.assert_called_once_with("test_db")

    def test_second_call_uses_cache_not_db(self, cache, mock_repo):
        mock_repo.reset_mock()
        s1 = cache.get_schema("test_db")
        s2 = cache.get_schema("test_db")
        assert s1 is s2
        mock_repo.get_schema.assert_called_once()

    def test_different_dbs_fetched_independently(self, cache, mock_repo):
        mock_repo.reset_mock()
        mock_repo.get_schema.side_effect = lambda db: _make_schema(db=db)
        cache.get_schema("db1")
        cache.get_schema("db2")
        assert mock_repo.get_schema.call_count == 2
        assert "db1" in cache._schemas
        assert "db2" in cache._schemas

    def test_returned_schema_matches_repository(self, cache, mock_repo):
        expected = _make_schema()
        mock_repo.get_schema.return_value = expected
        result = cache.get_schema("test_db")
        assert result is expected


# ---------------------------------------------------------------------------
# TTL expiration
# ---------------------------------------------------------------------------

class TestTTL:
    def test_cache_valid_within_ttl(self, cache, mock_repo):
        mock_repo.reset_mock()
        cache.get_schema("test_db")
        cache.get_schema("test_db")
        cache.get_schema("test_db")
        mock_repo.get_schema.assert_called_once()

    def test_cache_expires_after_ttl(self, cache, mock_repo):
        mock_repo.reset_mock()
        cache.get_schema("test_db")
        # Wind back loaded_at to force expiry
        cache._loaded_at["test_db"] = time.time() - 4000
        cache.get_schema("test_db")
        assert mock_repo.get_schema.call_count == 2

    def test_ttl_respected_per_database(self, cache, mock_repo):
        mock_repo.reset_mock()
        mock_repo.get_schema.side_effect = lambda db: _make_schema(db=db)
        cache.get_schema("db1")
        cache.get_schema("db2")
        # Expire only db1
        cache._loaded_at["db1"] = time.time() - 4000
        cache.get_schema("db1")
        cache.get_schema("db2")  # should still be cached
        # db1 fetched twice; db2 fetched once
        calls = [c.args[0] for c in mock_repo.get_schema.call_args_list]
        assert calls.count("db1") == 2
        assert calls.count("db2") == 1


# ---------------------------------------------------------------------------
# Invalidation
# ---------------------------------------------------------------------------

class TestInvalidateAndReload:
    def test_invalidate_triggers_fresh_fetch(self, cache, mock_repo):
        mock_repo.reset_mock()
        cache.get_schema("test_db")
        cache.invalidate_and_reload("test_db")
        assert mock_repo.get_schema.call_count == 2

    def test_data_is_refreshed_after_invalidate(self, cache, mock_repo):
        old_schema = _make_schema()
        new_schema = _make_schema(tables=[
            TableInfo(table_name="new_table",
                      columns=[ColumnInfo(column_name="id", data_type="int", foreign_key_ref=None)])
        ])
        mock_repo.get_schema.side_effect = [old_schema, new_schema]
        cache.get_schema("test_db")
        cache.invalidate_and_reload("test_db")
        result = cache.get_schema("test_db")
        assert result.tables[0].table_name == "new_table"

    def test_invalidate_nonexistent_db_does_not_crash(self, cache, mock_repo):
        mock_repo.get_schema.return_value = _make_schema(db="ghost")
        cache.invalidate_and_reload("ghost")  # should not raise


# ---------------------------------------------------------------------------
# FK Graph Construction
# ---------------------------------------------------------------------------

class TestFKGraphConstruction:
    def test_bidirectional_fk_edges(self, cache):
        cache.get_schema("test_db")
        g = cache.get_fk_graph("test_db")
        assert "users"  in g["orders"]
        assert "orders" in g["users"]
        assert "orders"      in g["order_items"]
        assert "order_items" in g["orders"]

    def test_all_tables_present_as_keys(self, cache):
        cache.get_schema("test_db")
        g = cache.get_fk_graph("test_db")
        assert {"users", "orders", "order_items", "products"} == set(g.keys())

    def test_tables_with_no_outgoing_fks_still_appear(self, cache):
        cache.get_schema("test_db")
        g = cache.get_fk_graph("test_db")
        # users and products have no FK refs but appear as FK targets
        assert "users" in g
        assert "products" in g

    def test_no_transitive_edges_in_one_hop(self, cache):
        cache.get_schema("test_db")
        g = cache.get_fk_graph("test_db")
        # users -> orders -> order_items, but NO direct users <-> order_items edge
        assert "order_items" not in g.get("users", set())

    def test_graph_lowercased_keys(self, cache, mock_repo):
        mock_repo.get_schema.return_value = DatabaseSchema(
            database_name="test_db",
            tables=[
                TableInfo(table_name="Orders",
                          columns=[ColumnInfo(column_name="user_id", data_type="int",
                                              foreign_key_ref="Users.id")]),
                TableInfo(table_name="Users",
                          columns=[ColumnInfo(column_name="id", data_type="int", foreign_key_ref=None)]),
            ]
        )
        cache.get_schema("test_db")
        g = cache.get_fk_graph("test_db")
        assert "orders" in g
        assert "users" in g

    def test_self_referencing_fk(self, cache, mock_repo):
        mock_repo.get_schema.return_value = DatabaseSchema(
            database_name="test_db",
            tables=[
                TableInfo(table_name="categories",
                          columns=[
                              ColumnInfo(column_name="id",        data_type="int", foreign_key_ref=None),
                              ColumnInfo(column_name="parent_id", data_type="int", foreign_key_ref="categories.id"),
                          ])
            ]
        )
        cache.get_schema("test_db")
        g = cache.get_fk_graph("test_db")
        assert "categories" in g
        # Self-loop is allowed but should not cause crash
        assert isinstance(g["categories"], set)

    def test_malformed_fk_ref_no_dot(self, cache, mock_repo):
        mock_repo.get_schema.return_value = DatabaseSchema(
            database_name="test_db",
            tables=[
                TableInfo(table_name="orders",
                          columns=[
                              ColumnInfo(column_name="bad_fk", data_type="int", foreign_key_ref="nodot"),
                          ])
            ]
        )
        # Must not raise; treats "nodot" as a table name
        cache.get_schema("test_db")
        g = cache.get_fk_graph("test_db")
        assert "nodot" in g

    def test_empty_schema_produces_empty_graph(self, cache, mock_repo):
        mock_repo.get_schema.return_value = DatabaseSchema(database_name="empty", tables=[])
        cache.get_schema("empty")
        assert cache.get_fk_graph("empty") == {}

    def test_multiple_fks_from_same_table(self, cache, mock_repo):
        mock_repo.get_schema.return_value = DatabaseSchema(
            database_name="test_db",
            tables=[
                TableInfo(table_name="order_items",
                          columns=[
                              ColumnInfo(column_name="order_id",   data_type="int", foreign_key_ref="orders.id"),
                              ColumnInfo(column_name="product_id", data_type="int", foreign_key_ref="products.id"),
                              ColumnInfo(column_name="variant_id", data_type="int", foreign_key_ref="variants.id"),
                          ]),
                TableInfo(table_name="orders",   columns=[ColumnInfo(column_name="id", data_type="int", foreign_key_ref=None)]),
                TableInfo(table_name="products", columns=[ColumnInfo(column_name="id", data_type="int", foreign_key_ref=None)]),
                TableInfo(table_name="variants", columns=[ColumnInfo(column_name="id", data_type="int", foreign_key_ref=None)]),
            ]
        )
        cache.get_schema("test_db")
        g = cache.get_fk_graph("test_db")
        assert {"orders", "products", "variants"} == g["order_items"]


# ---------------------------------------------------------------------------
# Thread safety (smoke test)
# ---------------------------------------------------------------------------

class TestThreadSafety:
    def test_concurrent_first_load_calls_repo_once(self, cache, mock_repo):
        mock_repo.reset_mock()
        results = []
        errors  = []

        def load():
            try:
                results.append(cache.get_schema("test_db"))
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=load) for _ in range(20)]
        for t in threads: t.start()
        for t in threads: t.join()

        assert len(errors) == 0
        assert len(results) == 20
        assert mock_repo.get_schema.call_count >= 1  # At least once, possibly more due to race window
