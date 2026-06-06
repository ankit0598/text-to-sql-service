from app.models.schema_models import TableInfo
from app.retrievers.schema_cache import SchemaCache
from app.retrievers.keyword_matcher import KeywordMatcher
from app.retrievers.graph_traversal import GraphTraversal
from app.retrievers.llm_schema_selector import LLMSchemaSelector
from app.core.config import settings


class HybridSchemaRetriever:
    """
    Three-layer hybrid schema retriever. Drop-in replacement for the
    old vector-DB-based SchemaRetriever — exposes the same interface:

        retrieve(database_name, question, top_k=5) -> list[str]

    Layer routing
    -------------
    Layer 1  Keyword matching  (~85 % of queries)
             Fast dictionary lookup against live table/column names.
             Zero cost, <10 ms.

    Layer 2  FK graph traversal  (~10 % of queries)
             Expands Layer-1 seed tables through foreign-key relationships.
             Zero cost, <50 ms.

    Layer 3  LLM fallback  (~5 % of queries)
             Used when keyword matching returns nothing OR when the schema
             is small enough to send in full (LLM_FALLBACK_SMALL_SCHEMA_SIZE).
             ~$0.01 per query, 1-2 s.

    All logic is schema-agnostic — no hardcoded table names or business rules.
    """

    # Minimum number of tables that Layer 2 must return before we consider
    # the result "good enough" to skip the LLM fallback.
    _MIN_SUFFICIENT = 1

    def __init__(self) -> None:
        self._cache = SchemaCache()
        self._keyword_matcher = KeywordMatcher(self._cache)
        self._graph_traversal = GraphTraversal(self._cache)
        self._llm_selector = LLMSchemaSelector()

    # ------------------------------------------------------------------
    # Public API (same signature as the old SchemaRetriever.retrieve)
    # ------------------------------------------------------------------

    def retrieve(
        self,
        database_name: str,
        question: str,
        top_k: int = 5,
    ) -> list[str]:
        """
        Return a list of schema document strings for *question*.

        Each string describes one table (name, columns, FK relationships)
        in the same format that the SQL generation prompts expect.
        """
        schema = self._cache.get_schema(database_name)
        total_tables = len(schema.tables)

        # ---- Layer 1: keyword matching ---------------------------------
        layer1_tables = self._keyword_matcher.match(database_name, question)

        use_llm = (
            len(layer1_tables) == 0
            or total_tables <= settings.LLM_FALLBACK_SMALL_SCHEMA_SIZE
        )

        if use_llm:
            # ---- Layer 3: LLM fallback ---------------------------------
            print(
                f"[HybridRetriever] Layer 3 (LLM) | "
                f"layer1_hit={len(layer1_tables)}, total_tables={total_tables}"
            )
            tables = self._llm_selector.select(database_name, question, self._cache)
            layer_used = "LLM"

            # If LLM also returns nothing, fall back to returning all tables
            # (better than empty context for SQL generation)
            if not tables:
                tables = schema.tables
                layer_used = "LLM_FALLBACK_ALL"
        else:
            # ---- Layer 2: FK graph traversal ---------------------------
            print(
                f"[HybridRetriever] Layer 2 (Graph) | "
                f"seed={len(layer1_tables)}, total_tables={total_tables}"
            )
            tables = self._graph_traversal.expand(
                database_name, layer1_tables, question
            )
            layer_used = "Graph"

            # Safety: if expansion somehow emptied, fall back to seed
            if not tables:
                tables = layer1_tables
                layer_used = "Keyword"

        # Cap to top_k
        tables = tables[:top_k]

        print(
            f"[HybridRetriever] layer_used={layer_used} | "
            f"returning {len(tables)} table(s): "
            + ", ".join(t.table_name for t in tables)
        )

        return [self._format_schema_context(t) for t in tables]

    # ------------------------------------------------------------------
    # Schema context formatter
    # ------------------------------------------------------------------

    @staticmethod
    def _format_schema_context(table: TableInfo) -> str:
        """
        Build a schema document string from a TableInfo object.

        Output format matches what the SQL generation prompts expect
        (same structure as the old SchemaIndexer._build_enhanced_document).
        No hardcoded business text — driven entirely by live schema data.
        """
        parts: list[str] = [f"Table: {table.table_name}"]

        # Columns
        parts.append("\n\nColumns:")
        for col in table.columns:
            line = f"- {col.column_name} ({col.data_type})"
            if col.foreign_key_ref:
                line += f" [FOREIGN KEY -> {col.foreign_key_ref}]"
            parts.append(line)

        # FK relationships section
        fk_cols = [col for col in table.columns if col.foreign_key_ref]
        if fk_cols:
            parts.append("\n\nForeign Key Relationships:")
            for col in fk_cols:
                parts.append(
                    f"- {col.column_name} references {col.foreign_key_ref}"
                )

        return "\n".join(parts)
