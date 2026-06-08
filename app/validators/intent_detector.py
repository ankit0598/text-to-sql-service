# filename: app/validators/intent_detector.py

from app.models.sql_intent import SQLIntent
from app.models.intent_detection_models import IntentDetectionResult
import re


class IntentDetector:
    """
    Enhanced intent detector with multi-layered classification.
    
    Detection Layers:
    1. Meta-query patterns (Schema introspection - NEW)
    2. Explicit DDL patterns (CREATE TABLE, ALTER TABLE, etc.)
    3. Query signal scoring (multiple indicators)
    4. Legacy keyword matching (backward compatibility)
    """
    
    # ============================================================
    # NEW: Meta-query patterns for schema introspection
    # ============================================================
    META_QUERY_PATTERNS = [
        # Table listing (allow variations with "all", "me", "the")
        r'\b(show|list|get|display)\s+(me\s+)?(all\s+)?tables?\b',
        r'\bwhat\s+tables?\b',
        r'\btables?\s+in\s+(the\s+)?database\b',
        r'\ball\s+tables?\b',
        
        # Column/schema inspection (more flexible matching)
        r'\b(show|list|get|display)\s+(me\s+)?(all\s+)?columns?\b',
        r'\ball\s+columns?\s+in\s+(the\s+)?database\b',
        r'\bcolumns?\s+in\s+(the\s+)?database\b',
        r'\bwhat\s+columns?\b',
        r'\bdescribe\s+table\b',
        r'\btable\s+schema\b',
        r'\btable\s+structure\b',
        r'\bcolumns?\s+(in|from)\s+(\w+\s+)?table\b',
        
        # Database metadata
        r'\bshow\s+databases?\b',
        r'\blist\s+databases?\b',
        r'\bdatabase\s+schema\b',
        r'\bschema\s+information\b',
        
        # Foreign key/relationship inspection
        r'\b(show|list|get)\s+(me\s+)?(all\s+)?foreign\s+keys?\b',
        r'\bforeign\s+keys?\s+in\b',
        r'\brelationships?\s+between\s+tables?\b',
        r'\btable\s+relationships?\b',
        r'\bwhat\s+(are\s+)?(the\s+)?foreign\s+keys?\b',
        
        # Primary key inspection
        r'\b(show|list|get)\s+(me\s+)?(all\s+)?primary\s+keys?\b',
        r'\bprimary\s+keys?\s+in\b',
        r'\bwhat\s+(are\s+)?(the\s+)?primary\s+keys?\b',
        
        # Index/constraint inspection
        r'\b(show|list|get)\s+(me\s+)?(all\s+)?indexes?\b',
        r'\bwhat\s+indexes?\b',
        r'\bindexes?\s+in\b',
        r'\b(show|list|get)\s+(me\s+)?constraints?\b',
        
        # View inspection
        r'\b(show|list|get)\s+(me\s+)?(all\s+)?views?\b',
        r'\bwhat\s+views?\b',
        r'\bviews?\s+in\s+(the\s+)?database\b',
    ]
    # ============================================================
    # END NEW SECTION
    # ============================================================
    
    # Query signal keywords with weights
    QUERY_SIGNALS = {
        # Strong query indicators (weight: 3)
        'show': 3, 'display': 3, 'list': 3, 'find': 3, 'get': 3,
        'calculate': 3, 'compute': 3, 'analyze': 3, 'compare': 3,
        'report': 3, 'dashboard': 3,
        
        # Analysis patterns (weight: 3)
        'cohort': 3, 'retention': 3, 'distribution': 3, 'trend': 3,
        'hierarchy': 3, 'parent-child': 3, 'recursive': 3,
        
        # Data retrieval verbs (weight: 2)
        'select': 2, 'query': 2, 'retrieve': 2, 'fetch': 2,
        'summarize': 2, 'aggregate': 2, 'group': 2,
        
        # Analytical questions (weight: 2)
        'top': 2, 'bottom': 2, 'average': 2, 'total': 2,
        'count': 2, 'sum': 2, 'percentage': 2,
        
        # Presentation verbs (weight: 1)
        'showing': 1, 'with': 1, 'include': 1, 'containing': 1
    }
    
    # DDL structure patterns (regex)
    DDL_PATTERNS = {
        SQLIntent.CREATE: [
            # Table creation
            r'\bcreate\s+table\b',
            # Alter table (treat as CREATE for now - DDL operation)
            r'\balter\s+.*\s+table\b',  # More flexible: "alter [something] table"
            r'\bdrop\s+.*\s+table\b',   # More flexible: "drop [something] table"
            r'\bcreate\s+.*\s+table\s+\w+\s*\(',
        ],
        SQLIntent.VIEW: [
            r'\bcreate\s+view\b',
            r'\balter\s+view\b',
            r'\bdrop\s+view\b',
        ],
        SQLIntent.STORED_PROCEDURE: [
            r'\bcreate\s+(procedure|proc)\b',
            r'\balter\s+(procedure|proc)\b',
            r'\bdrop\s+(procedure|proc)\b',
            r'\bcreate\s+stored\s+procedure\b',
        ],
        SQLIntent.FUNCTION: [
            r'\bcreate\s+function\b',
            r'\balter\s+function\b',
            r'\bdrop\s+function\b',
        ],
        SQLIntent.TRIGGER: [
            r'\bcreate\s+trigger\b',
            r'\balter\s+trigger\b',
            r'\bdrop\s+trigger\b',
        ],
        SQLIntent.INDEX: [
            r'\bcreate\s+(unique\s+)?index\b',
            r'\bdrop\s+index\b',
        ],
        SQLIntent.UPDATE: [
            r'\binsert\s+(into\s+)?\w+\b',
            r'\bupdate\s+\w+\b',
            r'\bdelete\s+from\b',
        ]
    }
    
    def detect(self, question: str) -> IntentDetectionResult:
        """
        Detect SQL intent using multi-layered approach.
        
        Args:
            question: Natural language question
        
        Returns:
            IntentDetectionResult with intent, reason, confidence, and detection_method
        """
        question_lower = question.lower()
        
        # ============================================================
        # NEW: Layer 0: Check for meta-query patterns (HIGHEST PRIORITY)
        # ============================================================
        if self._is_meta_query(question_lower):
            return IntentDetectionResult(
                intent=SQLIntent.SCHEMA.value,
                reason="Matched meta-query pattern: schema inspection/metadata inquiry",
                confidence=0.96,
                detection_method="pattern_match"
            )
        # ============================================================
        # END NEW SECTION
        # ============================================================
        
        # Layer 1: Check for explicit DDL patterns (HIGH PRIORITY)
        ddl_intent = self._detect_ddl_pattern(question_lower)
        if ddl_intent:
            return IntentDetectionResult(
                intent=ddl_intent.value,
                reason=f"Matched DDL pattern for {ddl_intent.value}",
                confidence=0.97,
                detection_method="pattern_match"
            )
        
        # Layer 2: Score query signals (MEDIUM PRIORITY)
        query_score = self._calculate_query_score(question_lower)
        
        # If strong query signals present (score >= 3), classify as QUERY
        if query_score >= 3:
            return IntentDetectionResult(
                intent=SQLIntent.QUERY.value,
                reason=f"Query signal score: {query_score} (>= 3). Keywords: show, find, select, etc.",
                confidence=0.92,
                detection_method="keyword_scoring"
            )
        
        # Layer 3: Legacy keyword matching (BACKWARD COMPATIBILITY)
        legacy_intent, legacy_confidence = self._legacy_detection(question_lower, query_score)
        
        return IntentDetectionResult(
            intent=legacy_intent.value,
            reason=f"Fallback to legacy detection. Query score: {query_score}",
            confidence=legacy_confidence,
            detection_method="legacy_fallback" if legacy_intent == SQLIntent.UNKNOWN else "keyword_matching"
        )
    
    def _detect_ddl_pattern(self, question: str) -> SQLIntent | None:
        """
        Detect explicit DDL patterns using regex.
        
        Args:
            question: Lowercase question text
        
        Returns:
            SQLIntent if DDL pattern detected, None otherwise
        """
        for intent, patterns in self.DDL_PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, question, re.IGNORECASE):
                    return intent
        return None
    
    # ============================================================
    # NEW: Meta-query detection method
    # ============================================================
    def _is_meta_query(self, question: str) -> bool:
        """
        Check if question matches meta-query patterns.
        
        Meta-queries are schema introspection queries that target
        system catalog tables (INFORMATION_SCHEMA, sys.*).
        
        Args:
            question: Lowercase question text
        
        Returns:
            True if meta-query pattern detected
        """
        for pattern in self.META_QUERY_PATTERNS:
            if re.search(pattern, question, re.IGNORECASE):
                return True
        return False
    # ============================================================
    # END NEW SECTION
    # ============================================================
    
    def _calculate_query_score(self, question: str) -> int:
        """
        Calculate query signal score based on keyword presence.
        
        Args:
            question: Lowercase question text
        
        Returns:
            Total query signal score
        """
        score = 0
        words = set(question.split())
        
        for signal, weight in self.QUERY_SIGNALS.items():
            # Check for exact word match or phrase match
            if signal in words or signal in question:
                score += weight
        
        return score
    
    def _legacy_detection(self, question: str, query_score: int) -> tuple[SQLIntent, float]:
        """
        Legacy keyword-based detection for backward compatibility.
        
        Args:
            question: Lowercase question text
            query_score: Query score from signal scoring
        
        Returns:
            Tuple of (Detected SQLIntent, confidence_score)
        """
        # Check for specific database object keywords (non-DDL context)
        # Note: These are now checked AFTER DDL patterns, so context is clearer
        
        if "stored procedure" in question:
            return (SQLIntent.STORED_PROCEDURE, 0.85)
        
        if "procedure" in question and "stored" not in question:
            # Could be ambiguous, check query score
            if query_score >= 1:
                return (SQLIntent.QUERY, 0.72)
            return (SQLIntent.STORED_PROCEDURE, 0.70)
        
        if "view" in question:
            # "view" without "create/alter/drop" context
            # Could mean "view the data" (QUERY) or "create view" (VIEW)
            if query_score >= 2:
                return (SQLIntent.QUERY, 0.78)
            return (SQLIntent.VIEW, 0.75)
        
        if "function" in question:
            if query_score >= 1:
                return (SQLIntent.QUERY, 0.73)
            return (SQLIntent.FUNCTION, 0.80)
        
        if "trigger" in question:
            return (SQLIntent.TRIGGER, 0.82)
        
        if "index" in question:
            if query_score >= 1:
                return (SQLIntent.QUERY, 0.74)
            return (SQLIntent.INDEX, 0.83)
        
        # Check for "table" in context (noun vs DDL)
        if "table" in question:
            # Check if it's likely a reference to an existing table (noun)
            if any(indicator in question for indicator in [
                "from the", "in the", "from table", "the table",
                "categories table", "users table", "orders table"
            ]):
                # Likely referencing existing table, check if query
                if query_score >= 1:
                    return (SQLIntent.QUERY, 0.76)
        
        # Original query detection keywords
        if any(word in question for word in [
            "select", "show", "find", "get", "list", "top"
        ]):
            return (SQLIntent.QUERY, 0.88)
        
        # If we have any query score, default to QUERY
        if query_score >= 1:
            return (SQLIntent.QUERY, 0.71)
        
        # Fallback to UNKNOWN
        return (SQLIntent.UNKNOWN, 0.50)
