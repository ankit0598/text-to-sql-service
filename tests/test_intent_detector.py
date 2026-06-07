# filename: tests/test_intent_detector.py

import pytest
from app.validators.intent_detector import IntentDetector
from app.models.sql_intent import SQLIntent


class TestIntentDetector:
    """Test suite for intent detection with regression prevention."""
    
    @pytest.fixture
    def detector(self):
        return IntentDetector()
    
    # ========================================
    # QUERY Intent Tests
    # ========================================
    
    def test_basic_query_keywords(self, detector):
        """Test basic query keywords."""
        test_cases = [
            "Show me all customers",
            "Find top 10 products by revenue",
            "List all orders from last month",
            "Get user details for id 123",
            "Select all active users",
        ]
        for question in test_cases:
            result = detector.detect(question)
            assert result.intent == SQLIntent.QUERY.value, f"Failed: {question}"
    
    def test_analytical_queries(self, detector):
        """Test analytical query patterns."""
        test_cases = [
            "Calculate monthly revenue trends",
            "Analyze customer cohort retention",
            "Compare sales by region",
            "Show revenue distribution by product category",
        ]
        for question in test_cases:
            result = detector.detect(question)
            assert result.intent == SQLIntent.QUERY.value, f"Failed: {question}"
    
    def test_hierarchy_queries(self, detector):
        """Test hierarchical/recursive query patterns."""
        test_cases = [
            "Create a product category hierarchy showing all parent-child relationships",
            "Show category hierarchy with full path from root",
            "Display recursive employee reporting structure",
        ]
        for question in test_cases:
            result = detector.detect(question)
            assert result.intent == SQLIntent.QUERY.value, f"Failed: {question}"
    
    def test_aggregate_queries(self, detector):
        """Test aggregation queries."""
        test_cases = [
            "Show top 5 customers by total spend",
            "Calculate average order value by month",
            "Count active users per region",
            "Sum revenue by product category",
        ]
        for question in test_cases:
            result = detector.detect(question)
            assert result.intent == SQLIntent.QUERY.value, f"Failed: {question}"
    
    def test_table_reference_in_query(self, detector):
        """Test queries that reference 'table' as a noun."""
        test_cases = [
            "Show all records from the orders table",
            "Find customers in the users table with high revenue",
            "List products from the categories table",
            "Get data from the order_items table where quantity > 5",
        ]
        for question in test_cases:
            result = detector.detect(question)
            assert result.intent == SQLIntent.QUERY.value, f"Failed: {question}"
    
    # ========================================
    # TABLE Intent Tests
    # ========================================
    
    def test_create_table_ddl(self, detector):
        """Test CREATE TABLE DDL statements."""
        test_cases = [
            "CREATE TABLE customers (id INT, name VARCHAR(100))",
            "Create table orders with id and total_amount columns",
            "create temporary table temp_results (user_id int, revenue decimal)",
        ]
        for question in test_cases:
            result = detector.detect(question)
            assert result.intent == SQLIntent.CREATE.value, f"Failed: {question}"
    
    def test_alter_table_ddl(self, detector):
        """Test ALTER TABLE statements."""
        test_cases = [
            "ALTER TABLE customers ADD COLUMN email VARCHAR(255)",
            "alter table orders drop column old_status",
        ]
        for question in test_cases:
            result = detector.detect(question)
            assert result.intent == SQLIntent.CREATE.value, f"Failed: {question}"
    
    def test_drop_table_ddl(self, detector):
        """Test DROP TABLE statements."""
        test_cases = [
            "DROP TABLE temp_results",
            "drop table if exists staging_data",
        ]
        for question in test_cases:
            result = detector.detect(question)
            assert result.intent == SQLIntent.CREATE.value, f"Failed: {question}"
    
    # ========================================
    # VIEW Intent Tests
    # ========================================
    
    def test_create_view_ddl(self, detector):
        """Test CREATE VIEW statements."""
        test_cases = [
            "CREATE VIEW customer_summary AS SELECT ...",
            "create view active_orders as select * from orders where status = 'active'",
        ]
        for question in test_cases:
            result = detector.detect(question)
            assert result.intent == SQLIntent.VIEW.value, f"Failed: {question}"
    
    def test_view_ambiguity_query_context(self, detector):
        """Test 'view' in query context (not DDL)."""
        test_cases = [
            "Show me a view of customer revenue",  # "view" as noun, but "show" is strong query signal
            "Display a view of monthly trends",
        ]
        for question in test_cases:
            result = detector.detect(question)
            assert result.intent == SQLIntent.QUERY.value, f"Failed: {question}"
    
    # ========================================
    # STORED_PROCEDURE Intent Tests
    # ========================================
    
    def test_stored_procedure_ddl(self, detector):
        """Test stored procedure DDL."""
        test_cases = [
            "CREATE PROCEDURE update_customer_status ...",
            "create stored procedure calculate_totals as begin ... end",
            "ALTER PROCEDURE update_inventory ...",
        ]
        for question in test_cases:
            result = detector.detect(question)
            assert result.intent == SQLIntent.STORED_PROCEDURE.value, f"Failed: {question}"
    
    # ========================================
    # FUNCTION Intent Tests
    # ========================================
    
    def test_function_ddl(self, detector):
        """Test function DDL."""
        test_cases = [
            "CREATE FUNCTION calculate_discount() RETURNS DECIMAL ...",
            "create function get_customer_tier(customer_id int) returns varchar(50)",
        ]
        for question in test_cases:
            result = detector.detect(question)
            assert result.intent == SQLIntent.FUNCTION.value, f"Failed: {question}"
    
    # ========================================
    # Regression Tests (Real-World Failures)
    # ========================================
    
    def test_regression_test_4_2(self, detector):
        """
        Regression test for Test 4.2 failure.
        
        This was incorrectly classified as CREATE instead of QUERY.
        """
        question = (
            "Create a product category hierarchy showing all parent-child "
            "relationships from the categories table, with the full path from root to each category."
        )
        result = detector.detect(question)
        assert result.intent == SQLIntent.QUERY.value
    
    def test_regression_cohort_analysis(self, detector):
        """Test cohort analysis queries."""
        question = (
            "Show monthly cohort retention: for users who made their first purchase "
            "in each month of 2024, calculate what percentage made a second purchase "
            "within 30 days, 60 days, and 90 days."
        )
        result = detector.detect(question)
        assert result.intent == SQLIntent.QUERY.value
    
    def test_regression_market_basket(self, detector):
        """Test market basket analysis."""
        question = (
            "Find products that are frequently bought together. For each product, "
            "show the top 5 other products that appear in the same order."
        )
        result = detector.detect(question)
        assert result.intent == SQLIntent.QUERY.value
