from app.prompts.system_prompt import SQL_SYSTEM_PROMPT

def build_sql_generation_prompt(
        user_question: str,
        schema_context: str
    ) -> str:

    return f"""{SQL_SYSTEM_PROMPT} Database Schema: {schema_context} User Question: {user_question}
            Generate SQL:
            """