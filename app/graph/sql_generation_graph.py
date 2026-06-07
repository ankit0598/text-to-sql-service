from langgraph.graph import StateGraph, END
from app.graph.state import SQLAgentState
from app.agents.intent_agent import IntentAgent
from app.agents.schema_agent import SchemaAgent
from app.agents.sql_generation_agent import SQLGenerationAgent
from app.agents.validation_agent import ValidationAgent
from app.agents.repair_agent import RepairAgent
from app.models.sql_intent import SQLIntent
import time

# Initialize agents
intent_agent = IntentAgent()
schema_agent = SchemaAgent()
sql_agent = SQLGenerationAgent()
validation_agent = ValidationAgent()
repair_agent = RepairAgent()

# Build workflow
workflow = StateGraph(SQLAgentState)
workflow.add_node("intent_agent", intent_agent.execute)
workflow.add_node("schema_agent", schema_agent.execute)
workflow.add_node("sql_agent", sql_agent.execute)
workflow.add_node("validation_agent", validation_agent.execute)
workflow.add_node("repair_agent", repair_agent.execute)

# Set entry point
workflow.set_entry_point("intent_agent")

# Intent-based routing
def route_intent(state: SQLAgentState) -> str:
    """Route based on detected intent."""
    # SCHEMA queries the catalog itself, so skip schema retrieval
    if state.intent == SQLIntent.SCHEMA.value:
        return "sql_agent"
    
    # All other intents need schema context
    if state.intent in [
        SQLIntent.CREATE.value,
        SQLIntent.UPDATE.value,
        SQLIntent.VIEW.value,
        SQLIntent.INDEX.value,
        SQLIntent.TRIGGER.value,
        SQLIntent.STORED_PROCEDURE.value,
        SQLIntent.FUNCTION.value,
        SQLIntent.QUERY.value
    ]:
        return "schema_agent"
    
    # Unknown intent defaults to schema retrieval first
    return "schema_agent"

workflow.add_conditional_edges(
    "intent_agent",
    route_intent,
    {
        "schema_agent": "schema_agent",
        "sql_agent": "sql_agent"
    }
)

# Keep original flow - everything goes through SQL generation
workflow.add_edge("schema_agent", "sql_agent")
workflow.add_edge("sql_agent", "validation_agent")

# Routing logic after validation
def route_validation(state: SQLAgentState) -> str:
    """Route based on validation result and retry count."""
    if state.validation_passed:
        return "success"
    if state.retry_count >= 3:
        return "failure"
    return "repair"

workflow.add_conditional_edges(
    "validation_agent",
    route_validation,
    {
        "success": END,
        "repair": "repair_agent",
        "failure": END
    }
)

workflow.add_edge("repair_agent", "validation_agent")

# Compile graph
_compiled_graph = workflow.compile()


def sql_generation_graph_with_timing(input_data: dict) -> dict:
    """
    Wrapper function that adds total execution timing to graph invocation.
    
    Args:
        input_data: Input dictionary with database_name and question
    
    Returns:
        Result dictionary with timing information
    """
    # Record start time
    start_time = time.perf_counter()
    
    # Add start time to state
    input_data['total_start_time'] = start_time
    
    # Invoke graph
    result = _compiled_graph.invoke(input_data)
    
    # Record end time
    end_time = time.perf_counter()
    total_duration = end_time - start_time
    
    # Add timing summary to result
    result['total_end_time'] = end_time
    result['timings']['total_execution'] = total_duration
    
    # Calculate LLM total time
    llm_time = 0
    for key, duration in result.get('timings', {}).items():
        if 'llm' in key.lower() or 'generation' in key.lower():
            llm_time += duration
    result['timings']['llm_total'] = llm_time
    
    print("\n" + "=" * 60)
    print("GRAPH EXECUTION COMPLETE")
    print(f"Total execution time: {total_duration:.3f}s")
    print(f"Total LLM time: {llm_time:.3f}s")
    print("=" * 60)
    
    return result


# Export the timed version as the default
sql_generation_graph = type('Graph', (), {
    'invoke': lambda self, input_data: sql_generation_graph_with_timing(input_data)
})()
