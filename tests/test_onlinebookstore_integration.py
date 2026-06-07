"""
Integration tests for OnlineBookstore database with complex real-world queries.

Tests 10+ complex SQL generation scenarios without executing against database.
Focus: Does endpoint generate valid SQL using real OnlineBookstore tables?
"""

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.services.database_registry import DatabaseRegistry
from app.retrievers.schema_cache import SchemaCache


@pytest.fixture
def client():
    """FastAPI test client with OnlineBookstore registered."""
    # DON'T reset singletons - they persist for the entire test session
    # Instead, just check if OnlineBookstore is already registered
    
    client = TestClient(app)
    registry = DatabaseRegistry.get_instance()
    
    try:
        # Try to find an existing OnlineBookstore registration
        all_dbs, total = registry.list_databases()
        ob_db = [db for db in all_dbs if db.database_name == "OnlineBookstore"]
        
        if not ob_db:
            # Register it if not found - this should work since service is running
            try:
                registry.add_database(
                    database_name="OnlineBookstore",
                    server="localhost",
                    description="Online bookstore e-commerce database"
                )
                print("✅ OnlineBookstore registered in fixture")
            except Exception as reg_error:
                print(f"❌ Failed to register OnlineBookstore: {reg_error}")
                pytest.skip(f"Could not register OnlineBookstore: {reg_error}")
    except Exception as e:
        print(f"❌ Fixture setup failed: {e}")
        pytest.skip(f"OnlineBookstore fixture failed: {e}")
    
    yield client


def get_onlinebookstore_id(client):
    """Helper: Get the correct OnlineBookstore database ID."""
    response = client.get("/api/v1/databases")
    data = response.json()
    ob_db = [db for db in data["databases"] if db["database_name"] == "OnlineBookstore"]
    return ob_db[0]["id"] if ob_db else "onlinebookstore"


class TestOnlineBookstoreSetupValidation:
    """Phase 1: Verify OnlineBookstore setup and schema."""
    
    def test_01_schema_validation_onlinebookstore_registered(self, client):
        """✅ Verify OnlineBookstore is registered and ACTIVE."""
        response = client.get("/api/v1/databases")
        assert response.status_code == 200
        data = response.json()
        
        db_names = [db["database_name"] for db in data["databases"]]
        assert "OnlineBookstore" in db_names, "OnlineBookstore not registered"
        
        ob_db = [db for db in data["databases"] if db["database_name"] == "OnlineBookstore"][0]
        assert ob_db["status"] == "ACTIVE", f"OnlineBookstore status is {ob_db['status']}"
    
    def test_02_schema_validation_database_id_lowercase(self, client):
        """✅ CRITICAL: Database ID must be lowercase for queries."""
        response = client.get("/api/v1/databases")
        data = response.json()
        
        ob_db = [db for db in data["databases"] if db["database_name"] == "OnlineBookstore"][0]
        # ID should be lowercase version of database name (with possible _1, _2 suffix)
        assert ob_db["id"].startswith("onlinebookstore"), f"ID should be lowercase, got '{ob_db['id']}'"
    
    def test_03_schema_validation_schema_loads(self, client):
        """✅ Verify OnlineBookstore schema loads successfully."""
        db_id = get_onlinebookstore_id(client)
        
        response = client.get(f"/api/v1/databases/{db_id}/schema")
        assert response.status_code == 200
        
        data = response.json()
        assert data["schema_loaded"] == True
        assert data["table_count"] > 0
        assert data["column_count"] > 0


class TestOnlineBookstoreComplexQueries:
    """Phase 2: Test 10+ complex real-world queries."""
    
    def test_query_01_multi_join_aggregation(self, client):
        """✅ Query 1: Multi-table JOINs with aggregation and filtering."""
        query = "Find the top 5 authors with most books sold in last quarter, including total revenue and average rating"
        db_id = get_onlinebookstore_id(client)
        
        response = client.post("/api/v1/generate-sql", json={"question": query, "database": db_id})
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True and data["sql"]
        assert data["sql_type"] == "SELECT" and data["is_valid"] == True
        assert data["risk_level"] == "LOW"
        assert len(data["tables_used"]) >= 2
    
    def test_query_02_cte_window_functions(self, client):
        """✅ Query 2: CTE with window functions for ranking."""
        query = "Using a CTE, rank customers by lifetime value, show top 20 with rank and average order value"
        db_id = get_onlinebookstore_id(client)
        
        response = client.post("/api/v1/generate-sql", json={"question": query, "database": db_id})
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True
        assert data["sql_type"] == "SELECT"
        assert "with" in data["sql"].lower()
    
    def test_query_03_case_statement(self, client):
        """✅ Query 3: Complex CASE statement for segmentation."""
        query = "Classify customers as VIP (>$10K), Premium ($5K-$10K), Regular ($1K-$5K), New (<$1K)"
        db_id = get_onlinebookstore_id(client)
        
        response = client.post("/api/v1/generate-sql", json={"question": query, "database": db_id})
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True and data["sql_type"] == "SELECT"
        assert "case" in data["sql"].lower() and "when" in data["sql"].lower()
    
    def test_query_04_stored_procedure(self, client):
        """✅ Query 4: CREATE PROCEDURE for batch operations."""
        query = "Create a stored procedure sp_GetTopBooksByCategory taking CategoryID parameter, returning top 10 books by rating"
        db_id = get_onlinebookstore_id(client)
        
        response = client.post("/api/v1/generate-sql", json={"question": query, "database": db_id})
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True and data["sql_type"] == "CREATE"
        assert "create procedure" in data["sql"].lower() or "create proc" in data["sql"].lower()
    
    def test_query_05_user_defined_function(self, client):
        """✅ Query 5: CREATE FUNCTION for business logic."""
        query = "Create a UDF calculating discount percentage by quantity: 5% for 1-10, 10% for 11-50, 15% for 50+"
        db_id = get_onlinebookstore_id(client)
        
        response = client.post("/api/v1/generate-sql", json={"question": query, "database": db_id})
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True and data["sql_type"] == "CREATE"
        assert "function" in data["sql"].lower()
    
    def test_query_06_insert_constraints(self, client):
        """✅ Query 6: INSERT with duplicate prevention."""
        query = "Add a new book with title, author, ISBN, price ensuring no duplicate ISBN entries"
        db_id = get_onlinebookstore_id(client)
        
        response = client.post("/api/v1/generate-sql", json={"question": query, "database": db_id})
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True and data["sql_type"] == "INSERT"
        assert data["risk_level"] in ["LOW", "MEDIUM"]
    
    def test_query_07_update_conditional(self, client):
        """✅ Query 7: UPDATE with conditional logic and date filtering."""
        query = "Update all Science Fiction books published before 2020 applying 15% discount on current price"
        db_id = get_onlinebookstore_id(client)
        
        response = client.post("/api/v1/generate-sql", json={"question": query, "database": db_id})
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True and data["sql_type"] == "UPDATE"
        assert data["risk_level"] == "HIGH" and "update" in data["sql"].lower()
    
    def test_query_08_delete_date_calc(self, client):
        """✅ Query 8: DELETE with date calculations and safety."""
        query = "Delete orders from customers inactive 2+ years but preserve customer records"
        db_id = get_onlinebookstore_id(client)
        
        response = client.post("/api/v1/generate-sql", json={"question": query, "database": db_id})
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True and data["sql_type"] == "DELETE"
        assert data["risk_level"] == "HIGH"
    
    def test_query_09_transaction(self, client):
        """✅ Query 9: Multi-step transaction with rollback."""
        query = "Transaction: deduct inventory, create order, update customer count, log to audit, with rollback on error"
        db_id = get_onlinebookstore_id(client)
        
        response = client.post("/api/v1/generate-sql", json={"question": query, "database": db_id})
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True
        assert "begin" in data["sql"].lower() or "transaction" in data["sql"].lower()
    
    def test_query_10_window_analytics(self, client):
        """✅ Query 10: Advanced analytics with window functions."""
        query = "Rank books per category by sales quantity, show cumulative revenue for top 5 categories"
        db_id = get_onlinebookstore_id(client)
        
        response = client.post("/api/v1/generate-sql", json={"question": query, "database": db_id})
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True and data["sql_type"] == "SELECT"
        assert any(x in data["sql"].lower() for x in ["partition by", "over", "row_number"])
    
    def test_query_11_exists_subqueries(self, client):
        """✅ Query 11: Complex subqueries with EXISTS/IN."""
        query = "Find authors in 3+ categories showing author name, category count, top-rated book per category"
        db_id = get_onlinebookstore_id(client)
        
        response = client.post("/api/v1/generate-sql", json={"question": query, "database": db_id})
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] == True and data["sql_type"] == "SELECT"
        assert any(x in data["sql"].lower() for x in ["exists", "in (", "group by"])


class TestOnlineBookstoreErrorHandling:
    """Phase 3: Error handling and edge cases."""
    
    def test_error_01_case_sensitivity(self, client):
        """✅ CRITICAL: Wrong case returns 404."""
        response = client.post("/api/v1/generate-sql", json={"question": "Show top books", "database": "OnlineBookstore"})
        assert response.status_code == 404
    
    def test_error_02_nonexistent_database(self, client):
        """✅ Non-existent database returns 404."""
        response = client.post("/api/v1/generate-sql", json={"question": "Show books", "database": "fakedatabase"})
        assert response.status_code == 404
    
    def test_error_03_response_fields(self, client):
        """✅ All required response fields present."""
        db_id = get_onlinebookstore_id(client)
        response = client.post("/api/v1/generate-sql", json={"question": "Top rated books", "database": db_id})
        
        assert response.status_code == 200
        data = response.json()
        
        for field in ["success", "question", "sql", "sql_type", "is_valid", "risk_level", "tables_used"]:
            assert field in data, f"Missing: {field}"


class TestOnlineBookstoreSQLValidation:
    """Phase 4: SQL syntax and semantic validation."""
    
    def test_sql_01_syntax_valid(self, client):
        """✅ Generated SQL has valid syntax."""
        db_id = get_onlinebookstore_id(client)
        
        for query in ["Top 10 best sellers this month", "Authors with avg rating > 4.5", "Customer trends by month"]:
            response = client.post("/api/v1/generate-sql", json={"question": query, "database": db_id})
            assert response.status_code == 200
            data = response.json()
            assert data["syntax_valid"] == True and data["is_valid"] == True
    
    def test_sql_02_tables_from_schema(self, client):
        """✅ Tables used are from OnlineBookstore schema."""
        db_id = get_onlinebookstore_id(client)
        response = client.post("/api/v1/generate-sql", json={"question": "Top 10 bestselling books by revenue", "database": db_id})
        
        assert response.status_code == 200
        data = response.json()
        assert len(data["tables_used"]) > 0 and all(isinstance(t, str) for t in data["tables_used"])


class TestOnlineBookstorePerformance:
    """Phase 5: Performance metrics."""
    
    def test_perf_01_generation_time(self, client):
        """✅ SQL generation completes reasonably fast."""
        import time
        db_id = get_onlinebookstore_id(client)
        
        start = time.time()
        response = client.post("/api/v1/generate-sql", json={"question": "Top 5 authors by sales", "database": db_id})
        elapsed = time.time() - start
        
        assert response.status_code == 200
        assert elapsed < 10.0
    
    def test_perf_02_timing_captured(self, client):
        """✅ Timing metrics are captured."""
        db_id = get_onlinebookstore_id(client)
        response = client.post("/api/v1/generate-sql", json={"question": "Books with reviews", "database": db_id})
        
        assert response.status_code == 200
        data = response.json()
        assert "timing" in data or "timing_breakdown" in data
