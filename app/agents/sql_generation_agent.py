# filename: app/agents/sql_generation_agent.py

from app.prompts.sql_generation_prompt import build_sql_generation_prompt
from app.agents.base_agent import BaseAgent
from app.graph.state import SQLAgentState
from app.clients.azure_openai_client import AzureOpenAIClient
from app.models.sql_intent import SQLIntent
import time


class SQLGenerationAgent(BaseAgent):
    """
    Generates SQL Server T-SQL artifacts using Azure OpenAI.
    Supports queries, stored procedures, views, functions, tables, indexes, triggers.
    """
    
    def __init__(self):
        self.client = AzureOpenAIClient()
    
    def execute(
        self,
        state: SQLAgentState
    ) -> SQLAgentState:
        start_time = self._start_timing(state, "sql_generation")
        print("\n" + "=" * 60)
        print("SQL GENERATION AGENT START")
        print(f"Intent: {state.intent}")
        print(f"Question: {state.question}")
        
        # For SCHEMA queries, don't use schema context (it biases the LLM)
        schema_context = "" if state.intent == SQLIntent.SCHEMA.value else state.schema_context
        
        # Build intent-specific SQL generation prompt
        prompt = build_sql_generation_prompt(
            intent=state.intent,
            user_question=state.question,
            schema_context=schema_context
        )

        prompt_duration = time.perf_counter() 
        state.timings["prompt_building"] = prompt_duration
        
        llm_start = time.perf_counter()
        # Generate SQL using Azure OpenAI
        sql = self.client.generate_completion(prompt)

        llm_duration = time.perf_counter() - llm_start
        state.timings["llm_generation"] = llm_duration
        
        # Update state
        state.generated_sql = sql
        
        print(f"\nGENERATED SQL:\n{sql}")
        print("SQL GENERATION AGENT END")
        print("=" * 60)

        self._end_timing(state, "sql_generation", start_time)
        
        return state
    
    def _clean_sql_response(self, response: str) -> str:
        """
        Remove markdown formatting and extra whitespace from LLM response.
        
        Sometimes Azure OpenAI returns SQL wrapped in markdown code blocks like:
        ```sql
        SELECT * FROM table;
        ```
        
        This method cleans that up to return just the SQL query.
        
        Args:
            response: Raw LLM response
        
        Returns:
            Cleaned SQL query
        """
        sql = response.strip()
        
        # Remove markdown code blocks
        if sql.startswith("```sql"):
            sql = sql.replace("```sql", "").replace("```", "").strip()
        elif sql.startswith("```"):
            sql = sql.replace("```", "").strip()
        
        return sql.strip()
