# filename: app/models/timing_models.py

from pydantic import BaseModel
from typing import Dict, Optional


class OperationTiming(BaseModel):
    """Timing details for a single operation."""
    seconds: float
    percentage: float


class TimingBreakdown(BaseModel):
    """Detailed timing breakdown for graph execution."""
    total_seconds: float
    breakdown: Dict[str, OperationTiming]


class TimingSummary(BaseModel):
    """High-level timing summary."""
    total_execution_time: float
    intent_detection_time: Optional[float] = None
    schema_retrieval_time: Optional[float] = None
    sql_generation_time: Optional[float] = None
    validation_time: Optional[float] = None
    repair_time: Optional[float] = None
    llm_total_time: Optional[float] = None
    
    class Config:
        json_schema_extra = {
            "example": {
                "total_execution_time": 3.456,
                "intent_detection_time": 0.523,
                "schema_retrieval_time": 0.412,
                "sql_generation_time": 1.876,
                "validation_time": 0.645,
                "repair_time": 0.0,
                "llm_total_time": 2.399
            }
        }
