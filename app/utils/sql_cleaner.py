# filename: sql_parser.py
import sqlglot

def clean_sql_response(sql: str) -> str:
    """Cleans LLM-generated SQL response into a single-line SQL string."""
    if not sql:
        return ""

    sql = str(sql)

    sql = sql.replace("```sql", "")
    sql = sql.replace("```", "")

    sql = sql.replace("\\n", " ")
    sql = sql.replace("\\r", " ")
    sql = sql.replace("\\t", " ")

    sql = sql.replace("\n", " ")
    sql = sql.replace("\r", " ")
    sql = sql.replace("\t", " ")

    sql = " ".join(sql.split())

    return sql.strip()

def format_sql_response(sql: str, dialect: str = "tsql") -> str:
    """Return readable multiline SQL for display, with a safe fallback."""
    cleaned_sql = clean_sql_response(sql)

    if not cleaned_sql:
        return ""

    try:
        return sqlglot.transpile(
            cleaned_sql,
            read=dialect,
            write=dialect,
            pretty=True,
        )[0].strip()
    except Exception:
        return fallback_format_sql(cleaned_sql)
    
def fallback_format_sql(sql: str) -> str:
    """Basic formatter used when sqlglot cannot format the SQL."""
    keywords = [
        " SELECT ",
        " FROM ",
        " INNER JOIN ",
        " LEFT JOIN ",
        " RIGHT JOIN ",
        " FULL JOIN ",
        " WHERE ",
        " GROUP BY ",
        " HAVING ",
        " ORDER BY ",
    ]

    formatted = f" {sql} "

    for keyword in keywords:
        formatted = formatted.replace(keyword, f"\n{keyword.strip()} ")

    return formatted.strip()
