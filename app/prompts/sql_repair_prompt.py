# filename: app/prompts/sql_repair_prompt.py

def build_sql_repair_prompt(
    question: str,
    schema_context: str,
    invalid_sql: str,
    validation_error: str,
    retry_count: int = 1,
    intent: str = None
) -> str:
    """
    Builds SQL repair prompt with error-specific guidance.
    
    Args:
        question: Original user question
        schema_context: Database schema context
        invalid_sql: Failed SQL statement
        validation_error: Validation error message
        retry_count: Current retry attempt
        intent: SQL artifact intent (optional)
    
    Returns:
        Repair prompt
    """
    
    # Analyze error and provide hints
    error_hints = _get_error_hints(validation_error, invalid_sql)
    
    # Add intent-specific guidance
    intent_guidance = _get_intent_guidance(intent) if intent else ""
    
    prompt = f"""You are fixing an INVALID SQL Server statement.

REPAIR ATTEMPT: {retry_count} of 3

ORIGINAL USER QUESTION:
{question}

ARTIFACT TYPE: {intent or "QUERY"}

AVAILABLE DATABASE SCHEMA (Use ONLY these columns):
{schema_context}

FAILED SQL STATEMENT:
{invalid_sql}

SQL SERVER VALIDATION ERROR:
{validation_error}

ERROR GUIDANCE:
{error_hints}

{intent_guidance}

REPAIR CHECKLIST:
- All columns exist in schema with exact names
- All table aliases are defined before use
- JOINs use proper foreign key relationships
- GROUP BY includes ALL non-aggregated SELECT columns
- SQL Server syntax (TOP not LIMIT, LEN not LENGTH)
- All columns qualified with table alias

COMMON FIXES:

Wrong: SELECT TOP 5 ...
Right: SELECT TOP (5) ...

Wrong: SELECT customer_id, name, SUM(total) GROUP BY customer_id
Right: SELECT customer_id, name, SUM(total) GROUP BY customer_id, name

Wrong: SELECT customer_id FROM customers c JOIN orders o
Right: SELECT c.customer_id FROM customers c JOIN orders o

Wrong: WHERE date > NOW() - 30
Right: WHERE date >= DATEADD(DAY, -30, GETDATE())

CRITICAL: Return ONLY the corrected SQL statement. No explanations. No markdown.

CORRECTED SQL STATEMENT:"""
    
    return prompt


def _get_error_hints(validation_error: str, invalid_sql: str) -> str:
    """
    Provides targeted fix guidance based on error type.
    """
    
    hints = []
    
    # Check for common error patterns
    if "Invalid column name" in validation_error or "does not exist" in validation_error:
        hints.append("ERROR: Column not found in schema. Check exact column names from schema above.")
    
    if "is invalid in the select list" in validation_error:
        hints.append("ERROR: GROUP BY missing columns. Add all non-aggregated SELECT columns to GROUP BY.")
    
    if "ambiguous" in validation_error.lower():
        hints.append("ERROR: Ambiguous column. Prefix ALL columns with table alias (e.g., c.customer_id).")
    
    if "syntax error" in validation_error.lower() and "TOP" in invalid_sql:
        hints.append("ERROR: TOP syntax issue. Use TOP (5) with parentheses.")
    
    if "LIMIT" in invalid_sql.upper():
        hints.append("ERROR: Wrong dialect. Replace LIMIT with TOP or OFFSET-FETCH syntax.")
    
    if not hints:
        hints.append(f"ERROR: {validation_error[:200]}")
        hints.append("STRATEGY: Review T-SQL syntax rules and verify column names match schema.")
    
    return "\n".join(hints)


def _get_intent_guidance(intent: str) -> str:
    """
    Provides intent-specific repair guidance.
    """
    
    guidance_map = {
        "STORED_PROCEDURE": """
STORED PROCEDURE SPECIFIC:
- Must start with CREATE PROCEDURE
- Include parameter declarations with @ prefix
- Use BEGIN/END blocks
- No GO statements in the SQL itself
""",
        "VIEW": """
VIEW SPECIFIC:
- Must start with CREATE VIEW
- Cannot include ORDER BY without TOP or OFFSET-FETCH
- Must be a valid SELECT statement
""",
        "FUNCTION": """
FUNCTION SPECIFIC:
- Must start with CREATE FUNCTION
- Include RETURNS clause with correct type
- Scalar functions need BEGIN/END and RETURN
- Table-valued functions need RETURN statement with table
""",
        "TABLE": """
TABLE SPECIFIC:
- Must start with CREATE TABLE
- Define all column types explicitly
- Include PRIMARY KEY constraint
- Foreign keys must reference existing tables/columns
""",
        "INDEX": """
INDEX SPECIFIC:
- Must start with CREATE INDEX
- Specify CLUSTERED or NONCLUSTERED
- Verify all columns exist in target table
- Index name should follow naming convention
""",
        "TRIGGER": """
TRIGGER SPECIFIC:
- Must start with CREATE TRIGGER
- Specify timing: AFTER or INSTEAD OF
- Specify event: INSERT, UPDATE, DELETE
- Use inserted/deleted tables correctly
"""
    }
    
    return guidance_map.get(intent, "")
