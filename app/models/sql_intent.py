# filename: app/models/sql_intent.py

from enum import Enum

class SQLIntent(str,Enum):
    QUERY = "QUERY"
    META_QUERY = "META_QUERY"  # NEW: Schema introspection queries
    STORED_PROCEDURE = "STORED_PROCEDURE"
    VIEW = "VIEW"
    FUNCTION = "FUNCTION"
    TABLE = "TABLE"
    INDEX = "INDEX"
    TRIGGER = "TRIGGER"
    SCRIPT = "SCRIPT"
    UNKNOWN = "UNKNOWN"
