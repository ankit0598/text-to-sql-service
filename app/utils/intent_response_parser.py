# filename: app/utils/intent_response_parser.py

import json
import logging
from typing import Optional
from app.models.intent_detection_models import IntentValidationResult

logger = logging.getLogger(__name__)


class IntentResponseParser:
    """
    Clean utility class to parse and validate LLM's intent validation response.
    
    Responsibilities:
    - Parse JSON from LLM response
    - Validate response format and constraints
    - Normalize intent names to valid values
    - Ensure confidence >= 0.7
    - Handle malformed responses gracefully
    """
    
    VALID_INTENTS = [
        "Query",
        "schema",
        "stored_procedure",
        "view",
        "function",
        "create",
        "update",
        "unknown"
    ]
    
    MIN_CONFIDENCE = 0.7
    
    @staticmethod
    def parse(raw_response: str) -> Optional[IntentValidationResult]:
        """
        Parse LLM's JSON response into IntentValidationResult.
        
        Args:
            raw_response: Raw text from LLM (may contain markdown, multiple JSONs, etc.)
        
        Returns:
            IntentValidationResult if valid, None if parsing fails
        """
        try:
            # Extract JSON from response (handle markdown code blocks)
            json_str = IntentResponseParser._extract_json(raw_response)
            if not json_str:
                logger.warning("[IntentResponseParser] Could not extract JSON from response")
                return None
            
            # Parse JSON
            data = json.loads(json_str)
            
            # Validate required fields
            required_fields = ["is_correct", "validated_intent", "confidence", "expected_tables", "reasoning"]
            missing = [f for f in required_fields if f not in data]
            if missing:
                logger.warning(f"[IntentResponseParser] Missing required fields: {missing}")
                return None
            
            # Validate and normalize intent
            validated_intent = IntentResponseParser._normalize_intent(data["validated_intent"])
            if not validated_intent:
                logger.warning(f"[IntentResponseParser] Invalid intent: {data['validated_intent']}")
                return None
            
            # Validate confidence
            confidence = float(data.get("confidence", 0.0))
            if confidence < IntentResponseParser.MIN_CONFIDENCE:
                logger.warning(f"[IntentResponseParser] Confidence below {IntentResponseParser.MIN_CONFIDENCE}: {confidence}")
                return None
            
            # Sanitize tables list
            expected_tables = data.get("expected_tables", [])
            if not isinstance(expected_tables, list):
                logger.warning("[IntentResponseParser] expected_tables is not a list")
                expected_tables = []
            
            # Clean table names (remove duplicates, convert to string)
            expected_tables = list(set(str(t).strip() for t in expected_tables if t))
            
            # Create result
            result = IntentValidationResult(
                is_correct=bool(data.get("is_correct", False)),
                validated_intent=validated_intent,
                confidence=min(confidence, 1.0),  # Cap at 1.0
                expected_tables=expected_tables,
                reasoning=str(data.get("reasoning", "")).strip(),
                llm_corrected=bool(data.get("llm_corrected", False))
            )
            
            logger.info(f"[IntentResponseParser] Successfully parsed intent validation: {result.validated_intent} (conf: {result.confidence:.2f})")
            return result
            
        except json.JSONDecodeError as e:
            logger.error(f"[IntentResponseParser] JSON parsing error: {e}")
            return None
        except Exception as e:
            logger.error(f"[IntentResponseParser] Unexpected error: {e}")
            return None
    
    @staticmethod
    def _extract_json(text: str) -> Optional[str]:
        """
        Extract JSON from text that may contain markdown or other content.
        
        Handles:
        - Plain JSON: {...}
        - Markdown code block: ```json {...} ```
        - Multiple JSONs: Returns the first valid one
        """
        # Try to find JSON block in markdown
        if "```json" in text:
            start = text.find("```json") + 7
            end = text.find("```", start)
            if end > start:
                return text[start:end].strip()
        
        if "```" in text:
            start = text.find("```") + 3
            end = text.find("```", start)
            if end > start:
                return text[start:end].strip()
        
        # Try plain JSON
        # Find first { and last }
        first_brace = text.find("{")
        last_brace = text.rfind("}")
        
        if first_brace >= 0 and last_brace > first_brace:
            candidate = text[first_brace:last_brace + 1]
            try:
                json.loads(candidate)
                return candidate
            except json.JSONDecodeError:
                pass
        
        return None
    
    @staticmethod
    def _normalize_intent(intent_name: str) -> Optional[str]:
        """
        Normalize intent name to valid SQLIntent value.
        
        Handles:
        - Case variations (QUERY, query, Query)
        - Underscores vs spaces (stored_procedure, stored procedure)
        - Typos/variations (select->Query, proc->stored_procedure)
        """
        if not intent_name:
            return None
        
        intent_lower = intent_name.lower().strip()
        
        # Exact matches
        for valid in IntentResponseParser.VALID_INTENTS:
            if intent_lower == valid.lower():
                return valid
        
        # Fuzzy matching for common variations
        variations = {
            "select": "Query",
            "select query": "Query",
            "data query": "Query",
            "get data": "Query",
            "retrieve": "Query",
            "show": "Query",
            "list": "Query",
            "find": "Query",
            
            "schema inspection": "schema",
            "metadata": "schema",
            "tables": "schema",
            "columns": "schema",
            "database schema": "schema",
            
            "proc": "stored_procedure",
            "procedure": "stored_procedure",
            "stored proc": "stored_procedure",
            
            "create table": "create",
            "create": "create",
            "alter": "create",
            "drop": "create",
            "ddl": "create",
            
            "insert": "update",
            "delete": "update",
            "modify": "update",
            "dml": "update",
            
            "func": "function",
            "stored function": "function",
            
            "create view": "view",
            "vw": "view",
        }
        
        return variations.get(intent_lower, None)
