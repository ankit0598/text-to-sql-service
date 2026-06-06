import re
from collections import deque

from app.models.schema_models import TableInfo
from app.retrievers.schema_cache import SchemaCache


# Keywords that signal the query involves multi-hop relationships
_TWO_HOP_KEYWORDS: frozenset[str] = frozenset({
    "related", "joined", "associated", "linked", "connected",
    "relationship", "through", "via", "indirect",
})

_MAX_TABLES = 10


class GraphTraversal:
    """
    Layer 2 schema retrieval: expands a seed set of tables by traversing
    the FK adjacency graph built from live schema metadata.

    Uses BFS with a configurable hop depth:
    - 1 hop (default): direct FK neighbours only
    - 2 hops: neighbours of neighbours — triggered when the question
      contains relationship keywords such as 'related', 'joined', etc.
    """

    def __init__(self, schema_cache: SchemaCache) -> None:
        self._cache = schema_cache

    def expand(
        self,
        database_name: str,
        seed_tables: list[TableInfo],
        question: str = "",
    ) -> list[TableInfo]:
        """
        Expand *seed_tables* through FK relationships.

        Returns the combined set (seeds + neighbours) as TableInfo objects,
        preserving seed order at the front. Capped at _MAX_TABLES entries.
        """
        if not seed_tables:
            return []

        hops = self._determine_hops(question)
        graph = self._cache.get_fk_graph(database_name)
        schema = self._cache.get_schema(database_name)

        # Build a fast lookup: lower-case table name -> TableInfo
        table_lookup: dict[str, TableInfo] = {
            t.table_name.lower(): t for t in schema.tables
        }

        seed_names = {t.table_name.lower() for t in seed_tables}
        visited: set[str] = set(seed_names)
        queue: deque[tuple[str, int]] = deque(
            (name, 0) for name in seed_names
        )
        # Maintain insertion order: seeds first, then discovered tables
        ordered: list[str] = list(seed_names)

        while queue:
            current, depth = queue.popleft()
            if depth >= hops:
                continue
            for neighbour in graph.get(current, set()):
                if neighbour not in visited:
                    visited.add(neighbour)
                    ordered.append(neighbour)
                    queue.append((neighbour, depth + 1))
                    if len(ordered) >= _MAX_TABLES:
                        break
            if len(ordered) >= _MAX_TABLES:
                break

        result = [
            table_lookup[name]
            for name in ordered
            if name in table_lookup
        ]

        new_count = len(result) - len(seed_tables)
        print(
            f"[GraphTraversal] {hops}-hop BFS | "
            f"seed={len(seed_tables)} -> expanded={len(result)} "
            f"(+{new_count} via FK)"
        )
        return result

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _determine_hops(question: str) -> int:
        """Return 2 if the question suggests multi-hop traversal, else 1."""
        tokens = set(re.split(r"\W+", question.lower()))
        if tokens & _TWO_HOP_KEYWORDS:
            return 2
        return 1
