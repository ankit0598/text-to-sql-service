# filename: app/agents/repair_agent.py

from app.agents.base_agent import BaseAgent
from app.graph.state import SQLAgentState
from app.prompts.sql_repair_prompt import build_sql_repair_prompt
from app.clients.azure_openai_client import AzureOpenAIClient
import time


class RepairAgent(BaseAgent):
    """
    Repairs invalid SQL using validation feedback.
    """
    def __init__(self):
        self.client = AzureOpenAIClient()

    def execute(self, state: SQLAgentState) -> SQLAgentState:
       
       start_time = self._start_timing(state, f"repair_attempt_{state.retry_count + 1}")
       
       print("\n" + "=" * 60)
       print("REPAIR AGENT START")

       print("Failed SQL:")
       print(state.generated_sql)

       print("Validation Error:")
       print(state.validation_message)

       prompt_start = time.perf_counter()

       prompt = build_sql_repair_prompt(
           question=state.question,
           schema_context=state.schema_context,
           invalid_sql=state.generated_sql,
           validation_error=state.validation_message,
           retry_count=state.retry_count,
           intent=state.intent
       )
       
       repaired_sql = self.client.generate_completion(prompt)

       state.generated_sql = repaired_sql
       state.retry_count += 1

       print("REPAIR AGENT END")
       print("=" * 60)

       self._end_timing(state, f"repair_attempt_{state.retry_count}", start_time)

       return state
