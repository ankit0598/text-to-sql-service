import sqlglot 
from app.models.validation_result import (ValidationResult)

class SQLValidator:
    """
    A class to validate SQL queries using sqlglot.
    """
    def validate(self, sql: str) -> ValidationResult:
        """
        Validate SQL syntax.
        Args: 
            sql: Generated SQL statement
            
            Returns:
                ValidationResult
                """
            sqlglot.parse(sql)
            return ValidationResult(is_valid=True, error_message="")
        except sqlglot.errors.ParseError as e:
            return ValidationResult(is_valid=False, error_message=str(e))