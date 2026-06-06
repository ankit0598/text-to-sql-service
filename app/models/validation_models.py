from pydantic import BaseModel

class SQLValidationResult(BaseModel):
    is_valid: bool
    errors: list[str]
    warnings: list[str]
    tables_used: list[str]
    columns_used: list[str]
    risk_level: str