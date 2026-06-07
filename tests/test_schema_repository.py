from app.database.schema_repository import (SchemaRepository)

repo = SchemaRepository()

schema = repo.get_schema("AI_SQL_ASSISTANT")

# TODO: These methods need to be implemented in SchemaRepository
# print(repo.get_all_tables("AI_SQL_ASSISTANT"))
# print(repo.get_columns_by_table("AI_SQL_ASSISTANT"))


# for table in schema.tables:
#     print(f"\nTable: {table.table_name}")
#     for column in table.columns:
#         print(
#             f"{column.column_name}"
#             f"({column.data_type})"
#         )

