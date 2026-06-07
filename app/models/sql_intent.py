# filename: app/models/sql_intent.py

from enum import Enum

class SQLIntent(str,Enum):
    QUERY = "Query"
    SCHEMA = "schema"
    STORED_PROCEDURE = "stored_procedure"
    VIEW = "view"
    FUNCTION = "function"
    CREATE = "create"
    UPDATE = "update"
    INDEX = "index"
    TRIGGER = "trigger"
    UNKNOWN = "unknown"
