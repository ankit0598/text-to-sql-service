from app.graph.sql_generation_graph import ( sql_generation_graph)

result = (sql_generation_graph.invoke(
    {
        "database_name":"AI_SQL_ASSISTANT",
        "question": "Show top 5 customers by revenue"
    }
)
)

print (result)