# filename: app/prompts/sql_generation_prompt.py

from app.prompts.system_prompt import SQL_SYSTEM_PROMPT
from app.models.sql_intent import SQLIntent


def build_sql_generation_prompt(
    intent: str,
    user_question: str,
    schema_context: str
) -> str:
    """
    Builds intent-specific SQL generation prompt for Microsoft SQL Server.
    
    Args:
        intent: Detected SQL artifact intent (QUERY, TABLE, VIEW, etc.)
        user_question: User's natural language question
        schema_context: Retrieved schema context
    
    Returns:
        Complete prompt for LLM
    """
    
    # Route to intent-specific prompt builder
    if intent == SQLIntent.QUERY.value:
        return _build_query_prompt(user_question, schema_context)
    elif intent == SQLIntent.SCHEMA.value:
        return _build_meta_query_prompt(user_question, schema_context)
    elif intent == SQLIntent.STORED_PROCEDURE.value:
        return _build_stored_procedure_prompt(user_question, schema_context)
    elif intent == SQLIntent.VIEW.value:
        return _build_view_prompt(user_question, schema_context)
    elif intent == SQLIntent.FUNCTION.value:
        return _build_function_prompt(user_question, schema_context)
    elif intent == SQLIntent.CREATE.value:
        return _build_table_prompt(user_question, schema_context)
    elif intent == SQLIntent.UPDATE.value:
        return _build_update_prompt(user_question, schema_context)
    elif intent == SQLIntent.INDEX.value:
        return _build_index_prompt(user_question, schema_context)
    elif intent == SQLIntent.TRIGGER.value:
        return _build_trigger_prompt(user_question, schema_context)
    else:
        # Fallback to generic prompt
        return _build_query_prompt(user_question, schema_context)


def _build_meta_query_prompt(user_question: str, schema_context: str) -> str:
    """Build metadata query prompt using INFORMATION_SCHEMA."""
    
    # schema_context is intentionally ignored for META_QUERY
    prompt = f"""{SQL_SYSTEM_PROMPT}

THIS IS A METADATA QUERY - Query the database schema, NOT the data.

USER-FOCUSED OUTPUT RULES:
- Return ONLY what the user explicitly asked for
- If they ask for "tables", return ONLY table names (TABLE_NAME)
- If they ask for "columns", return TABLE_NAME + COLUMN_NAME + DATA_TYPE (3 fields max)
- If they ask for "foreign keys", return the relationship (table.column -> referenced_table.referenced_column)
- DO NOT dump every available metadata field (TABLE_SCHEMA, ORDINAL_POSITION, CHARACTER_MAXIMUM_LENGTH, etc.) unless the user explicitly asks for detailed metadata
- Keep output simple and clean

CRITICAL INSTRUCTIONS:
- Use INFORMATION_SCHEMA views (TABLES, COLUMNS, TABLE_CONSTRAINTS, etc.)
- Use sys catalog views (sys.tables, sys.columns, sys.foreign_keys, etc.)
- DO NOT use table value constructors or hardcoded VALUES
- Return ALL tables/columns/constraints unless user asks for specific ones
- Query the ENTIRE metadata catalog

METADATA QUERY PATTERNS:

Pattern 1 - List ALL Tables (PREFERRED):
Question: What tables are in the database?
SQL: SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE = 'BASE TABLE' AND TABLE_SCHEMA = 'dbo' ORDER BY TABLE_NAME;

Pattern 1 - Alternative:
Question: What tables are in the database?
SQL: SELECT name AS table_name FROM sys.tables WHERE type = 'U' ORDER BY name;

Pattern 2 - Specific Table Columns:
Question: Show me the columns in the customers table
SQL: SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = 'customers' AND TABLE_SCHEMA = 'dbo' ORDER BY ORDINAL_POSITION;

Pattern 3 - ALL Columns (USER-FOCUSED - only 3 fields):
Question: Show me all columns in the database
SQL: SELECT TABLE_NAME, COLUMN_NAME, DATA_TYPE FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA = 'dbo' ORDER BY TABLE_NAME, ORDINAL_POSITION;

Pattern 4 - Foreign Keys:
Question: What are the foreign keys?
SQL: SELECT 
    OBJECT_NAME(f.parent_object_id) AS table_name,
    COL_NAME(fc.parent_object_id, fc.parent_column_id) AS column_name,
    OBJECT_NAME(f.referenced_object_id) AS referenced_table,
    COL_NAME(fc.referenced_object_id, fc.referenced_column_id) AS referenced_column
FROM sys.foreign_keys AS f
INNER JOIN sys.foreign_key_columns AS fc ON f.object_id = fc.constraint_object_id
ORDER BY table_name;

Pattern 5 - Primary Keys:
Question: Show primary keys
SQL: SELECT 
    tc.TABLE_NAME,
    kcu.COLUMN_NAME
FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
INNER JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE kcu 
    ON tc.CONSTRAINT_NAME = kcu.CONSTRAINT_NAME
WHERE tc.CONSTRAINT_TYPE = 'PRIMARY KEY'
    AND tc.TABLE_SCHEMA = 'dbo'
ORDER BY tc.TABLE_NAME;

USER QUESTION: {user_question}

STRICT RULES:
1. Use ONLY INFORMATION_SCHEMA or sys catalog views
2. DO NOT filter results to specific tables unless the user explicitly asks
3. If question is "What tables?" - return ALL user tables (TABLE_SCHEMA = 'dbo')
4. Return simple, direct metadata queries with MINIMAL fields
5. For "show columns" queries, return ONLY: TABLE_NAME, COLUMN_NAME, DATA_TYPE (3 fields)
6. Return ONLY the SQL query - no explanations or markdown

GENERATED METADATA QUERY:"""
    
    return prompt


def _build_query_prompt(user_question: str, schema_context: str) -> str:
    """Build SELECT query generation prompt."""
    
    prompt = f"""{SQL_SYSTEM_PROMPT}

DATABASE SCHEMA (Use ONLY these tables and columns):
{schema_context}

QUERY PATTERN EXAMPLES:

Example 1 - Simple Aggregation:
Question: Show total revenue by customer
SQL: SELECT c.customer_id, c.customer_name, SUM(o.order_total) AS total_revenue FROM customers c INNER JOIN orders o ON c.customer_id = o.customer_id GROUP BY c.customer_id, c.customer_name ORDER BY total_revenue DESC;

Example 2 - Top N Query:
Question: Top 10 customers by order count
SQL: SELECT TOP (10) c.customer_id, c.customer_name, COUNT(o.order_id) AS order_count FROM customers c INNER JOIN orders o ON c.customer_id = o.customer_id GROUP BY c.customer_id, c.customer_name ORDER BY order_count DESC;

Example 3 - Date Filtering:
Question: Orders from last 30 days
SQL: SELECT order_id, customer_id, order_total, order_date FROM orders WHERE order_date >= DATEADD(DAY, -30, GETDATE()) ORDER BY order_date DESC;

USER QUESTION: {user_question}

INSTRUCTIONS:
1. Use only tables and columns from schema above
2. Verify all column names match schema exactly
3. Use proper JOIN conditions based on foreign keys
4. Include all non-aggregated columns in GROUP BY
5. Return ONLY the SQL query - no explanations or markdown

GENERATED SQL QUERY:"""
    
    return prompt


def _build_stored_procedure_prompt(user_question: str, schema_context: str) -> str:
    """Build stored procedure generation prompt."""
    
    prompt = f"""{SQL_SYSTEM_PROMPT}

DATABASE SCHEMA (Use ONLY these tables and columns):
{schema_context}

STORED PROCEDURE EXAMPLES:

Example 1 - Parameterized Query:
Question: Create procedure to get customer orders by customer ID
SQL:
CREATE PROCEDURE GetCustomerOrders
    @CustomerID INT
AS
BEGIN
    SELECT o.order_id, o.order_date, o.order_total
    FROM orders o
    WHERE o.customer_id = @CustomerID
    ORDER BY o.order_date DESC;
END;

Example 2 - Insert/Update Logic:
Question: Create procedure to update customer status
SQL:
CREATE PROCEDURE UpdateCustomerStatus
    @CustomerID INT,
    @NewStatus VARCHAR(50)
AS
BEGIN
    UPDATE customers
    SET status = @NewStatus,
        updated_date = GETDATE()
    WHERE customer_id = @CustomerID;
END;

USER QUESTION: {user_question}

INSTRUCTIONS:
1. Use CREATE PROCEDURE syntax
2. Define appropriate parameters with correct data types
3. Use BEGIN/END blocks
4. Follow schema constraints
5. Return ONLY the SQL - no explanations

GENERATED STORED PROCEDURE:"""
    
    return prompt


def _build_view_prompt(user_question: str, schema_context: str) -> str:
    """Build view generation prompt."""
    
    prompt = f"""{SQL_SYSTEM_PROMPT}

DATABASE SCHEMA (Use ONLY these tables and columns):
{schema_context}

VIEW EXAMPLES:

Example 1 - Aggregated View:
Question: Create view for customer order summaries
SQL:
CREATE VIEW vw_CustomerOrderSummary AS
SELECT 
    c.customer_id,
    c.customer_name,
    COUNT(o.order_id) AS total_orders,
    SUM(o.order_total) AS total_revenue
FROM customers c
LEFT JOIN orders o ON c.customer_id = o.customer_id
GROUP BY c.customer_id, c.customer_name;

USER QUESTION: {user_question}

INSTRUCTIONS:
1. Use CREATE VIEW syntax
2. Include proper JOINs based on foreign keys
3. Follow GROUP BY rules for aggregations
4. Return ONLY the SQL - no explanations

GENERATED VIEW:"""
    
    return prompt


def _build_function_prompt(user_question: str, schema_context: str) -> str:
    """Build function generation prompt."""
    
    prompt = f"""{SQL_SYSTEM_PROMPT}

DATABASE SCHEMA (Use ONLY these tables and columns):
{schema_context}

FUNCTION EXAMPLES:

Example 1 - Scalar Function:
Question: Create function to calculate customer lifetime value
SQL:
CREATE FUNCTION dbo.CalculateCustomerLTV (@CustomerID INT)
RETURNS DECIMAL(18,2)
AS
BEGIN
    DECLARE @LTV DECIMAL(18,2);
    SELECT @LTV = SUM(order_total)
    FROM orders
    WHERE customer_id = @CustomerID;
    RETURN ISNULL(@LTV, 0);
END;

USER QUESTION: {user_question}

INSTRUCTIONS:
1. Use CREATE FUNCTION syntax
2. Define return type correctly
3. Use RETURNS clause
4. Include BEGIN/END block
5. Return ONLY the SQL - no explanations

GENERATED FUNCTION:"""
    
    return prompt


def _build_table_prompt(user_question: str, schema_context: str) -> str:
    """Build table creation prompt."""
    
    prompt = f"""{SQL_SYSTEM_PROMPT}

DATABASE SCHEMA (Reference existing tables and relationships):
{schema_context}

TABLE CREATION EXAMPLES:

Example 1 - Basic Table:
Question: Create customer addresses table
SQL:
CREATE TABLE customer_addresses (
    address_id INT PRIMARY KEY IDENTITY(1,1),
    customer_id INT NOT NULL,
    address_line1 VARCHAR(255) NOT NULL,
    city VARCHAR(100),
    state VARCHAR(50),
    zip_code VARCHAR(20),
    created_date DATETIME DEFAULT GETDATE(),
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);

USER QUESTION: {user_question}

INSTRUCTIONS:
1. Use appropriate data types
2. Define PRIMARY KEY
3. Include FOREIGN KEY constraints if referencing existing tables
4. Add NOT NULL where appropriate
5. Return ONLY the SQL - no explanations

GENERATED TABLE:"""
    
    return prompt


def _build_index_prompt(user_question: str, schema_context: str) -> str:
    """Build index creation prompt."""
    
    prompt = f"""{SQL_SYSTEM_PROMPT}

DATABASE SCHEMA (Use ONLY these tables and columns):
{schema_context}

INDEX EXAMPLES:

Example 1 - Single Column Index:
Question: Create index on customer email
SQL:
CREATE NONCLUSTERED INDEX IX_customers_email
ON customers (email);

Example 2 - Composite Index:
Question: Create index on orders by customer and date
SQL:
CREATE NONCLUSTERED INDEX IX_orders_customer_date
ON orders (customer_id, order_date DESC);

USER QUESTION: {user_question}

INSTRUCTIONS:
1. Use CREATE INDEX syntax
2. Verify columns exist in specified table
3. Use appropriate index type (CLUSTERED/NONCLUSTERED)
4. Return ONLY the SQL - no explanations

GENERATED INDEX:"""
    
    return prompt


def _build_trigger_prompt(user_question: str, schema_context: str) -> str:
    """Build trigger generation prompt."""
    
    prompt = f"""{SQL_SYSTEM_PROMPT}

DATABASE SCHEMA (Use ONLY these tables and columns):
{schema_context}

TRIGGER EXAMPLES:

Example 1 - Audit Trigger:
Question: Create trigger to log customer updates
SQL:
CREATE TRIGGER trg_CustomerUpdateAudit
ON customers
AFTER UPDATE
AS
BEGIN
    INSERT INTO customer_audit_log (customer_id, change_date, changed_by)
    SELECT customer_id, GETDATE(), SUSER_NAME()
    FROM inserted;
END;

USER QUESTION: {user_question}

INSTRUCTIONS:
1. Use CREATE TRIGGER syntax
2. Specify timing (AFTER/INSTEAD OF)
3. Specify event (INSERT/UPDATE/DELETE)
4. Use inserted/deleted tables correctly
5. Return ONLY the SQL - no explanations

GENERATED TRIGGER:"""
    
    return prompt


def _build_update_prompt(user_question: str, schema_context: str) -> str:
    """Build INSERT/UPDATE/DELETE prompt."""
    
    prompt = f"""{SQL_SYSTEM_PROMPT}

DATABASE SCHEMA (Use ONLY these tables and columns):
{schema_context}

UPDATE/INSERT/DELETE EXAMPLES:

Example 1 - INSERT:
Question: Add new customer order
SQL:
INSERT INTO orders (customer_id, order_date, total_amount)
VALUES (123, GETDATE(), 500.00);

Example 2 - UPDATE:
Question: Update customer status to active
SQL:
UPDATE customers
SET status = 'active', updated_date = GETDATE()
WHERE customer_id = 456;

Example 3 - DELETE:
Question: Remove cancelled orders
SQL:
DELETE FROM orders
WHERE status = 'cancelled' AND order_date < DATEADD(MONTH, -6, GETDATE());

USER QUESTION: {user_question}

INSTRUCTIONS:
1. Use appropriate DML statement (INSERT/UPDATE/DELETE)
2. Verify all referenced columns exist
3. Include WHERE clause for UPDATE/DELETE (except bulk inserts)
4. Use proper date functions (GETDATE(), DATEADD, etc.)
5. Return ONLY the SQL - no explanations

GENERATED SQL:"""
    
    return prompt
