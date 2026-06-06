# filename: app/graph/state.py

from dataclasses import dataclass, field
from typing import Dict, Any

@dataclass
class SQLAgentState:
    """
    Shared state passed between LangGraph agents.
    
    Validation Fields:
        validation_passed: Authoritative validation result (schema + syntax)
        validation_message: Detailed validation feedback
        is_valid: Kept in sync with validation_passed
    
    Metadata Fields:
        sql_type: Type of SQL statement (SELECT, CREATE_TABLE, etc.)
        risk_level: Risk assessment (LOW, MEDIUM, HIGH, CRITICAL)
        tables_used: List of tables referenced in SQL
        columns_used: List of columns referenced in SQL
    
    Control Flow:
        retry_count: Number of repair attempts made
    """
    database_name: str
    question: str

    intent: str | None = None
    schema_context: str | None = None
    generated_sql: str | None = None

    # Validation results (authoritative - SINGLE SOURCE OF TRUTH)
    validation_passed: bool = False
    validation_message: str | None = None
    syntax_valid: bool | None = None  
    schema_valid: bool | None = None 

    # Metadata fields for response population
    sql_type: str | None = None
    risk_level: str | None = None
    tables_used: list[str] = field(default_factory=list)
    columns_used: list[str] = field(default_factory=list)
    is_valid: bool = False  

    # Timing fields
    timings: Dict[str, float] = field(default_factory=dict)
    timing_details: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    total_start_time: float | None = None
    total_end_time: float | None = None

    retry_count: int = 0
