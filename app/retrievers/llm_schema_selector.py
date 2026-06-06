from app.models.schema_models import TableInfo
from app.retrievers.schema_cache import SchemaCache
from app.clients.azure_openai_client import AzureOpenAIClient


class LLMSchemaSelector:
    """
    Layer 3 schema retrieval: asks the LLM to select relevant tables
    from a compact listing of the live schema.

    Triggered when:
    - Layer 1 (keyword matching) found zero tables, OR
    - The schema is small enough that sending the full table list to the LLM
      is cheap and reliable (controlled by LLM_FALLBACK_SMALL_SCHEMA_SIZE).

    No hardcoded table names or business descriptions are used.
    The prompt is built entirely from live schema metadata.
    """

    def __init__(self) -> None:
        self._client = AzureOpenAIClient()

    def select(
        self,
        database_name: str,
        question: str,
        schema_cache: SchemaCache,
    ) -> list[TableInfo]:
        """
        Ask the LLM which tables are relevant for *question* and return
        the corresponding TableInfo objects.

        Returns an empty list if the LLM response cannot be parsed or
        produces no valid table names.
        """
        schema = schema_cache.get_schema(database_name)

        # Build a fast lookup: lower-case name -> TableInfo
        table_lookup: dict[str, TableInfo] = {
            t.table_name.lower(): t for t in schema.tables
        }

        prompt = self._build_prompt(question, schema.tables)

        print(f"[LLMSchemaSelector] Calling LLM fallback for {len(schema.tables)} tables")

        try:
            raw_response = self._client.generate_completion(prompt)
        except Exception as exc:
            print(f"[LLMSchemaSelector] LLM call failed: {exc}")
            return []

        selected = self._parse_response(raw_response, table_lookup)

        print(
            f"[LLMSchemaSelector] LLM selected {len(selected)} table(s): "
            + ", ".join(t.table_name for t in selected)
        )
        return selected

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _build_prompt(question: str, tables: list[TableInfo]) -> str:
        """
        Build a compact prompt listing every table with its columns.
        No hardcoded descriptions — only data from live schema.
        """
        lines: list[str] = [
            "You are a SQL expert. Given the database tables below and a user question,",
            "return ONLY the names of the tables needed to answer the question.",
            "Respond with a comma-separated list of table names and nothing else.",
            "",
            "DATABASE TABLES:",
        ]

        for table in tables:
            col_names = ", ".join(
                col.column_name for col in table.columns
            )
            lines.append(f"- {table.table_name}: {col_names}")

        lines += [
            "",
            f'USER QUESTION: "{question}"',
            "",
            "Relevant tables (comma-separated, no explanation):",
        ]

        return "\n".join(lines)

    @staticmethod
    def _parse_response(
        raw: str,
        table_lookup: dict[str, TableInfo],
    ) -> list[TableInfo]:
        """
        Parse a comma-separated list of table names from the LLM response.
        Only returns tables that actually exist in the schema.
        """
        if not raw:
            return []

        result: list[TableInfo] = []
        seen: set[str] = set()

        for token in raw.split(","):
            name = token.strip().lower()
            # Strip any surrounding quotes or backticks the LLM may add
            name = name.strip("'\"` ")
            if name and name not in seen and name in table_lookup:
                result.append(table_lookup[name])
                seen.add(name)

        return result
