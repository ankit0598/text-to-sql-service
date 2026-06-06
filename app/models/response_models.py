# filename: app/models/response_models.py

from pydantic import BaseModel
from typing import Dict, Optional
from app.models.timing_models import TimingSummary


class SQLGenerationResponse(BaseModel):
    success: bool
    question: str
    sql: str
    formatted_sql: str | None = None
    sql_type: str
    risk_level: str
    tables_used: list[str]
    columns_used: list[str]
    dialect: str

    # Validation fields
    is_valid: bool  # Authoritative graph validation result
    syntax_valid: bool  # Parser-level syntax check
    schema_valid: Optional[bool] = None
    validation_message: str  # Detailed validation feedback

    # Repair tracking
    repair_attempted: bool  # Whether repair loop was triggered
    retry_count: int  # Number of repair attempts

    # Performance tracking
    timing: TimingSummary  # High-level timing summary
    timing_breakdown: Optional[Dict[str, float]] = None  # Optional: detailed breakdown


    class Config:
        json_schema_extra = {
            "example": {
                "success": True,
                "question": "Show all customers",
                "sql": "SELECT * FROM customers;",
                "sql_type": "SELECT",
                "risk_level": "LOW",
                "tables_used": ["customers"],
                "columns_used": ["*"],
                "dialect": "tsql",
                "is_valid": True,
                "syntax_valid": True,
                "validation_message": "SQL validation successful.",
                "repair_attempted": False,
                "retry_count": 0,
                "timing": {
                    "total_execution_time": 3.456,
                    "intent_detection_time": 0.523,
                    "schema_retrieval_time": 0.412,
                    "sql_generation_time": 1.876,
                    "validation_time": 0.645,
                    "repair_time": None,
                    "llm_total_time": 2.399
                },
                "timing_breakdown": {
                    "intent_detection": 0.523,
                    "schema_retrieval": 0.412,
                    "schema_retrieval_query": 0.389,
                    "sql_generation": 1.876,
                    "prompt_building": 0.034,
                    "llm_generation": 1.812,
                    "sql_cleaning": 0.030,
                    "validation": 0.645,
                    "schema_validation": 0.521,
                    "metadata_extraction": 0.124,
                    "total_execution": 3.456,
                    "llm_total": 2.399
                }
            }
        }
