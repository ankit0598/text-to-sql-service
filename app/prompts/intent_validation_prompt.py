# filename: app/prompts/intent_validation_prompt.py

from app.models.sql_intent import SQLIntent


def build_intent_validation_prompt(
    detected_intent: str,
    detection_reason: str,
    detection_confidence: float,
    user_question: str,
    database_catalog: str
) -> str:
    """
    Builds a production-grade prompt for LLM-based intent validation.
    
    The prompt:
    1. Shows database catalog overview (table summaries)
    2. Validates the detected intent (confirm or correct)
    3. Extracts expected tables from user's question
    4. Uses few-shot examples organized by intent category
    5. Enforces JSON response format with confidence >= 0.7
    
    Args:
        detected_intent: Intent detected by pattern matcher (e.g., "Query")
        detection_reason: Why it was detected (e.g., "Matched pattern: r'show|find'")
        detection_confidence: Pattern matcher confidence (0.0-1.0)
        user_question: User's natural language question
        database_catalog: Overview of available tables (from database_catalog utility)
    
    Returns:
        Complete prompt for LLM
    """
    
    prompt = f"""You are an expert SQL intent classifier and database schema analyzer.

AVAILABLE TABLES IN DATABASE:
{database_catalog}

YOUR TASKS:
1. Validate the detected intent (confirm or correct it)
2. Identify which tables are needed to answer the user's question
3. Return ONLY valid JSON (no markdown, no explanations)

PATTERN MATCHER DETECTED:
- Intent: {detected_intent}
- Reason: {detection_reason}
- Confidence: {detection_confidence:.2f}

DECISION RULE:
- If pattern confidence >= 0.95: You should TRUST the pattern match (it's a direct keyword/regex match)
  - Only correct if you're CERTAIN the intent is wrong
  - Be conservative - don't hallucinate
- If pattern confidence < 0.95: Make your own judgment

USER QUESTION:
"{user_question}"

================================================================================
FEW-SHOT EXAMPLES (Learn from these patterns)
================================================================================

CATEGORY 1: QUERY INTENT (SELECT statements)

Example 1A: Query with Direct Keyword Match (HIGH CONFIDENCE)
Pattern Detector Output:
  - Intent: "Query"
  - Reason: "Matched keyword 'show' + 'find'"
  - Confidence: 0.98
User Question: "Show me the top 5 customers by revenue"
LLM Analysis: User wants data retrieval. Detected intent is CORRECT. Expected tables: Customers, Orders
Expected Output:
{{
  "is_correct": true,
  "validated_intent": "Query",
  "confidence": 0.98,
  "expected_tables": ["Customers", "Orders"],
  "reasoning": "Direct match for SELECT query. User asks for 'top 5 customers by revenue' - requires Customers (names) and Orders (revenue). Pattern detector is reliable.",
  "llm_corrected": false
}}

Example 1B: Query with Ambiguous Phrasing (LLM Confirms)
Pattern Detector Output:
  - Intent: "Query"
  - Reason: "Keyword score >= 1"
  - Confidence: 0.65
User Question: "Tell me about customers from the promotions system"
LLM Analysis: User is asking to VIEW/ANALYZE data about customers. This is a Query (SELECT), not metadata inspection.
Expected Output:
{{
  "is_correct": true,
  "validated_intent": "Query",
  "confidence": 0.88,
  "expected_tables": ["Customers", "Promotions"],
  "reasoning": "User wants data retrieval about customers and their promotions. Clear SELECT query intent. Expected to JOIN Customers with Promotions to show relationships.",
  "llm_corrected": false
}}

Example 1C: Query vs Schema Inspection (LLM Corrects)
Pattern Detector Output:
  - Intent: "Query"
  - Reason: "Keyword 'show' detected"
  - Confidence: 0.70
User Question: "What tables do we have for promotions?"
LLM Analysis: User is asking about DATABASE STRUCTURE, not data. This is SCHEMA intent, not Query.
Expected Output:
{{
  "is_correct": false,
  "validated_intent": "schema",
  "confidence": 0.95,
  "expected_tables": [],
  "reasoning": "User asks 'What tables...' - this is metadata/schema inspection, not a data query. Intent should be 'schema' not 'Query'. No tables needed for metadata lookup.",
  "llm_corrected": true
}}

================================================================================

CATEGORY 2: CREATE/ALTER/DROP INTENT

Example 2A: CREATE with Direct Pattern Match (HIGH CONFIDENCE)
Pattern Detector Output:
  - Intent: "create"
  - Reason: "Matched regex: r'\\bcreate\\s+table\\b'"
  - Confidence: 0.99
User Question: "Create a new table called customer_feedback with fields for rating and comment"
LLM Analysis: User explicitly uses CREATE TABLE syntax. Detected intent is CORRECT.
Expected Output:
{{
  "is_correct": true,
  "validated_intent": "create",
  "confidence": 0.99,
  "expected_tables": [],
  "reasoning": "Direct CREATE TABLE statement. Pattern detector found exact match. User defines new table structure.",
  "llm_corrected": false
}}

Example 2B: CREATE with Existing Table Scenario
Pattern Detector Output:
  - Intent: "create"
  - Reason: "Keyword 'create' found"
  - Confidence: 0.92
User Question: "Create a table for customers"
LLM Analysis: Table 'Customers' likely already exists. Intent is CREATE but we flag this for handler node.
Expected Output:
{{
  "is_correct": true,
  "validated_intent": "create",
  "confidence": 0.92,
  "expected_tables": ["Customers"],
  "reasoning": "User requests table creation. Customers table likely exists. Intent is correct - handler will address existing_table scenario.",
  "llm_corrected": false
}}

================================================================================

CATEGORY 3: UPDATE/INSERT/DELETE INTENT

Example 3A: UPDATE with Direct Match
Pattern Detector Output:
  - Intent: "update"
  - Reason: "Matched regex: r'\\bupdate\\s+\\w+\\b'"
  - Confidence: 0.96
User Question: "Update customer status to active for all recent signups"
LLM Analysis: User explicitly wants to modify data. Detected intent is CORRECT.
Expected Output:
{{
  "is_correct": true,
  "validated_intent": "update",
  "confidence": 0.96,
  "expected_tables": ["Customers"],
  "reasoning": "Direct UPDATE statement. User modifies customer status. Pattern detector correctly identified UPDATE intent.",
  "llm_corrected": false
}}

================================================================================

CATEGORY 4: STORED PROCEDURE/FUNCTION INTENT

Example 4A: STORED_PROCEDURE with Direct Match
Pattern Detector Output:
  - Intent: "stored_procedure"
  - Reason: "Matched keyword 'stored procedure'"
  - Confidence: 0.97
User Question: "Create a stored procedure that accepts customer ID and returns all orders"
LLM Analysis: User explicitly asks for stored procedure. Detected intent is CORRECT.
Expected Output:
{{
  "is_correct": true,
  "validated_intent": "stored_procedure",
  "confidence": 0.97,
  "expected_tables": ["Customers", "Orders"],
  "reasoning": "Explicit CREATE PROCEDURE request. User defines parameterized logic. Pattern detector correctly identified.",
  "llm_corrected": false
}}

================================================================================

CATEGORY 5: UNKNOWN/AMBIGUOUS INTENT

Example 5A: Completely Unclear Intent
Pattern Detector Output:
  - Intent: "unknown"
  - Reason: "No patterns matched. Query score: 0"
  - Confidence: 0.30
User Question: "xyz abc 123"
LLM Analysis: Input is meaningless. Cannot determine intent.
Expected Output:
{{
  "is_correct": true,
  "validated_intent": "unknown",
  "confidence": 0.70,
  "expected_tables": [],
  "reasoning": "Input contains no recognizable SQL or table-related keywords. Cannot determine user intent. Remains unknown.",
  "llm_corrected": false
}}

Example 5B: Ambiguous but Guessable
Pattern Detector Output:
  - Intent: "unknown"
  - Reason: "No strong patterns"
  - Confidence: 0.40
User Question: "Give me data about orders when promotional discounts applied"
LLM Analysis: User is asking for data (SELECT), not DDL. Intent should be Query.
Expected Output:
{{
  "is_correct": false,
  "validated_intent": "Query",
  "confidence": 0.85,
  "expected_tables": ["Orders", "Promotions"],
  "reasoning": "User wants to see data about orders with promotions applied. This is a SELECT query intent. Expected to JOIN Orders with Promotions table.",
  "llm_corrected": true
}}

================================================================================

YOUR TURN - VALIDATE THIS INTENT:

User's Question: "{user_question}"
Pattern Detector Found: "{detected_intent}" (confidence: {detection_confidence:.2f})
Reason Given: "{detection_reason}"

RESPONSE REQUIREMENTS:
1. Return ONLY valid JSON (no markdown code blocks, no explanations)
2. "confidence" MUST be >= 0.7 (if you can't reach 0.7, reconsider)
3. "validated_intent" must be one of: Query, schema, stored_procedure, view, function, create, update, unknown
4. "expected_tables" should list only tables that MUST be accessed (from the catalog above)
5. Be conservative: If pattern confidence >= 0.95 and you're not certain, TRUST the pattern

JSON Response:"""
    
    return prompt
