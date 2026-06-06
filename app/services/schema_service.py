# filename: app/services/schema_service.py

from app.database.schema_repository import SchemaRepository


class SchemaService:
    def __init__(self):
        self.schema_repository = SchemaRepository()

    def get_schema_context(
            self,
            database_name: str) -> str:
        
        schema = self.schema_repository.get_schema(database_name)
        context_parts = []
        context_parts.append(f"Database: {schema.database_name}\n")

        for table in schema.tables:
            context_parts.append(f"Table: {table.table_name}")
            context_parts.append("Columns:")

            for column in table.columns:
                if column.foreign_key_ref:
                    context_parts.append(
                        f"- {column.column_name} ({column.data_type}) -> FK: {column.foreign_key_ref}"
                    )
                else:
                    context_parts.append(
                        f"- {column.column_name} ({column.data_type})"
                    )
            
            context_parts.append("")

        return "\n".join(context_parts)
