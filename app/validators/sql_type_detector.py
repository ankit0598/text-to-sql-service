# filename: app/validators/sql_type_detector.py

from sqlglot import expressions
from app.utils.sql_parser import SQLParser


class SQLTypeDetector:
    @staticmethod 
    def detect(sql: str) -> str:
        """
        Detect SQL statement type with CREATE subtype classification.
        
        Returns specific type like CREATE_TABLE, CREATE_VIEW, CREATE_PROCEDURE, etc.
        """
        try:
            parsed = SQLParser.parse_sql(sql)
            
            if isinstance(parsed, expressions.Select):
                return "SELECT"
            if isinstance(parsed, expressions.Insert):
                return "INSERT"
            if isinstance(parsed, expressions.Update):
                return "UPDATE"
            if isinstance(parsed, expressions.Delete):
                return "DELETE"
            if isinstance(parsed, expressions.Drop):
                return "DROP"
            if isinstance(parsed, expressions.Alter):
                return "ALTER"
            
            # Handle CREATE with subtypes
            if isinstance(parsed, expressions.Create):
                return SQLTypeDetector._classify_create_statement(sql, parsed)
            
            return "UNKNOWN"
        
        except Exception:
            return "UNKNOWN"
    
    @staticmethod
    def _classify_create_statement(sql: str, parsed) -> str:
        """
        Classify CREATE statement subtypes.
        
        Args:
            sql: Original SQL string
            parsed: Parsed AST
        
        Returns:
            Specific CREATE subtype (CREATE_TABLE, CREATE_VIEW, etc.)
        """
        sql_upper = sql.upper()
        
        # Check for specific CREATE types
        if "CREATE TABLE" in sql_upper or "CREATE OR REPLACE TABLE" in sql_upper:
            return "CREATE_TABLE"
        
        if "CREATE VIEW" in sql_upper or "CREATE OR REPLACE VIEW" in sql_upper:
            return "CREATE_VIEW"
        
        if "CREATE PROCEDURE" in sql_upper or "CREATE PROC" in sql_upper:
            return "CREATE_PROCEDURE"
        
        if "CREATE FUNCTION" in sql_upper:
            return "CREATE_FUNCTION"
        
        if "CREATE INDEX" in sql_upper or "CREATE UNIQUE INDEX" in sql_upper:
            return "CREATE_INDEX"
        
        if "CREATE TRIGGER" in sql_upper:
            return "CREATE_TRIGGER"
        
        # Default to generic CREATE if subtype not recognized
        return "CREATE"
