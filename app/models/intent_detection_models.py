# filename: app/models/intent_detection_models.py

from pydantic import BaseModel, Field
from typing import Optional, List


class IntentDetectionResult(BaseModel):
    """
    Result of intent detection using pattern-matching rules.
    
    Attributes:
        intent: Detected SQLIntent value (e.g., "Query", "Create", "Update")
        reason: Human-readable reason for detection (e.g., "Matched pattern: r'show|find|get'")
        confidence: Confidence score 0.0-1.0 (0.95+ = direct pattern match, < 0.95 = heuristic)
        detection_method: How intent was detected ("pattern_match", "keyword_scoring", "legacy_fallback", "unknown")
    """
    intent: str = Field(..., description="Detected SQL intent")
    reason: str = Field(..., description="Reason for detection")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score 0.0-1.0")
    detection_method: str = Field(..., description="Detection method used")


class IntentValidationResult(BaseModel):
    """
    Result of LLM-based intent validation and table extraction.
    
    Attributes:
        is_correct: Whether LLM confirmed the detected intent is correct
        validated_intent: Final validated intent (may differ from detected)
        confidence: LLM confidence in validation (must be >= 0.7)
        expected_tables: List of table names expected to be used in SQL
        reasoning: LLM's reasoning for validation decision
        llm_corrected: Whether LLM changed the original intent
    """
    is_correct: bool = Field(..., description="Whether detected intent is correct")
    validated_intent: str = Field(..., description="Final validated intent")
    confidence: float = Field(..., ge=0.7, le=1.0, description="Confidence >= 0.7")
    expected_tables: List[str] = Field(default_factory=list, description="Expected table names")
    reasoning: str = Field(..., description="LLM's reasoning")
    llm_corrected: bool = Field(default=False, description="Whether LLM changed original intent")
