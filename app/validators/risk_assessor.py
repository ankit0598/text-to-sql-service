# filename: app/validators/risk_assessor.py

class RiskAssessor:
    RISK_MAPPING = {
        # Query operations - LOW
        "SELECT": "LOW",
        "CREATE_VIEW": "LOW",
        
        # Insert/Create operations - MEDIUM
        "INSERT": "MEDIUM",
        "CREATE_TABLE": "MEDIUM",
        "CREATE_INDEX": "MEDIUM",
        "CREATE_FUNCTION": "MEDIUM",
        
        # Update/Delete operations - HIGH
        "UPDATE": "HIGH",
        "DELETE": "HIGH",
        "MERGE": "HIGH",
        "CREATE_PROCEDURE": "HIGH",
        "CREATE_TRIGGER": "HIGH",
        
        # Schema modification - CRITICAL
        "ALTER": "CRITICAL",
        "ALTER_TABLE": "CRITICAL",
        "DROP": "CRITICAL",
        "DROP_TABLE": "CRITICAL",
        "DROP_VIEW": "CRITICAL",
        "DROP_INDEX": "CRITICAL",
        "DROP_PROCEDURE": "CRITICAL",
        
        # Generic fallbacks
        "CREATE": "MEDIUM",
        "UNKNOWN": "UNKNOWN"
    }

    @classmethod
    def assess(cls, sql_type: str) -> str:
        """
        Assess risk level based on SQL statement type.
        
        Args:
            sql_type: SQL type from SQLTypeDetector
        
        Returns:
            Risk level: LOW, MEDIUM, HIGH, CRITICAL, or UNKNOWN
        """
        return cls.RISK_MAPPING.get(
            sql_type,
            "UNKNOWN"
        )
