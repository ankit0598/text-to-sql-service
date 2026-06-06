from app.services.schema_service import SchemaService

service = SchemaService()

context = service.get_schema_context("AI_SQL_ASSISTANT")

print(context)