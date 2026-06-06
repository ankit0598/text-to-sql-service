from app.validators.sql_validator import (SQLValidator)

validator = SQLValidator()

result = validator.validate(
database_name="AI_SQL_ASSISTANT",
sql="""select * from customers"""
)
print(result)