import re
from dataclasses import dataclass, field

from app.models.schema_models import TableInfo
from app.retrievers.schema_cache import SchemaCache


# Common English stopwords that carry no schema signal
_STOPWORDS: frozenset[str] = frozenset({
    "a", "an", "the", "of", "in", "on", "at", "to", "for", "is", "are",
    "was", "were", "be", "been", "being", "have", "has", "had", "do", "does",
    "did", "will", "would", "could", "should", "may", "might", "shall",
    "and", "or", "but", "not", "with", "by", "from", "as", "into", "through",
    "that", "this", "these", "those", "it", "its", "all", "any", "some",
    "no", "nor", "so", "yet", "both", "either", "each", "every", "which",
    "who", "whom", "whose", "what", "how", "when", "where", "why", "if",
    "then", "than", "too", "very", "just", "me", "my", "we", "our", "you",
    "your", "he", "she", "his", "her", "they", "their", "get", "give",
    "show", "list", "find", "tell", "using", "use", "per", "about", "more",
})

# Signal weights — tuned so a single exact match always wins over partial matches
_WEIGHT_EXACT_TABLE = 10
_WEIGHT_TABLE_TOKEN = 5
_WEIGHT_COLUMN_EXACT = 3
_WEIGHT_SINGULAR = 2


@dataclass
class _TableScore:
    table: TableInfo
    score: int = 0
    signals: list[str] = field(default_factory=list)


def _tokenize(text: str) -> list[str]:
    """Lower-case, split on non-word characters and underscores, remove stopwords."""
    raw = re.split(r"[\W_]+", text.lower())
    return [t for t in raw if t and t not in _STOPWORDS]


class KeywordMatcher:
    """
    Layer 1 schema retrieval: purely keyword-based matching against live schema.

    No hardcoded table names, descriptions, or business rules.
    All signals are derived from the actual DatabaseSchema loaded at runtime.
    """

    def __init__(self, schema_cache: SchemaCache) -> None:
        self._cache = schema_cache

    def match(self, database_name: str, question: str) -> list[TableInfo]:
        """
        Match question tokens against live schema metadata.

        Returns a list of TableInfo objects sorted by descending confidence
        score. Returns an empty list when no signal is found.
        """
        schema = self._cache.get_schema(database_name)
        question_tokens = set(_tokenize(question))

        # Build per-table scores
        scores: dict[str, _TableScore] = {
            t.table_name.lower(): _TableScore(table=t)
            for t in schema.tables
        }

        for table in schema.tables:
            key = table.table_name.lower()
            entry = scores[key]

            # --- Signal a: exact table name match -----------------------
            if key in question_tokens:
                entry.score += _WEIGHT_EXACT_TABLE
                entry.signals.append(f"exact_table:{key}")

            # --- Signal b: table name token match (split on _) ----------
            table_parts = [p for p in key.split("_") if p not in _STOPWORDS]
            for part in table_parts:
                if part in question_tokens:
                    entry.score += _WEIGHT_TABLE_TOKEN
                    entry.signals.append(f"table_token:{part}")

            # --- Signal c: column name exact match ----------------------
            for col in table.columns:
                col_lower = col.column_name.lower()
                if col_lower in question_tokens:
                    entry.score += _WEIGHT_COLUMN_EXACT
                    entry.signals.append(f"column:{col_lower}")
                # Also check column parts split on underscore
                else:
                    col_parts = [p for p in col_lower.split("_") if p not in _STOPWORDS]
                    for part in col_parts:
                        if part in question_tokens:
                            entry.score += _WEIGHT_COLUMN_EXACT
                            entry.signals.append(f"column_part:{part}")
                            break  # Only add once per column

            # --- Signal d: plural / singular normalisation --------------
            # Strip trailing 's' from question tokens and match table name
            for token in question_tokens:
                if token.endswith("s") and token[:-1] == key:
                    entry.score += _WEIGHT_SINGULAR
                    entry.signals.append(f"singular:{token}->{key}")
                # Also handle table name ending in 's' matched by singular token
                if key.endswith("s") and key[:-1] == token:
                    entry.score += _WEIGHT_SINGULAR
                    entry.signals.append(f"plural:{token}->{key}")

        # Filter out zero-score tables and sort descending
        matched = [s for s in scores.values() if s.score > 0]
        matched.sort(key=lambda s: s.score, reverse=True)

        if matched:
            print(
                f"[KeywordMatcher] {len(matched)} table(s) matched | "
                + ", ".join(
                    f"{s.table.table_name}(score={s.score})" for s in matched[:5]
                )
            )

        return [s.table for s in matched]
