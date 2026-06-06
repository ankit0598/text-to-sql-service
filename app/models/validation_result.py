from dataclasses import dataclass
from typing import Optional, List

@dataclass
class ValidationResult:
    """
    Result of SQL validation.
    
    Attributes:
        is_valid: Whether validation passed
        message: Detailed validation message
        syntax_valid: Whether SQL syntax is valid (optional)
        schema_valid: Whether schema references are valid (optional)
        errors: List of specific validation errors (optional)
    """
    is_valid: bool
    message: str
    syntax_valid: Optional[bool] = None
    schema_valid: Optional[bool] = None
    errors: Optional[List[str]] = None