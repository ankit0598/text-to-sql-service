# filename: tests/test_intent_agent.py

import pytest
from app.agents.intent_agent import IntentAgent
from app.graph.state import SQLAgentState
from app.models.sql_intent import SQLIntent


class TestIntentAgent:
    """Integration tests for IntentAgent."""
    
    @pytest.fixture
    def agent(self):
        return IntentAgent()
    
    def test_agent_updates_state_correctly(self, agent):
        """Test that agent properly updates state."""
        state = SQLAgentState(
            database_name="test_db",
            question="Show top 10 customers by revenue"
        )
        
        result = agent.execute(state)
        
        assert result.intent == SQLIntent.QUERY.value
        assert "intent_detection" in result.timings
    
    def test_agent_handles_hierarchy_query(self, agent):
        """Test the specific failure case from Test 4.2."""
        state = SQLAgentState(
            database_name="AI_SQL_ASSISTANT",
            question=(
                "Create a product category hierarchy showing all parent-child "
                "relationships from the categories table, with the full path from root to each category."
            )
        )
        
        result = agent.execute(state)
        
        assert result.intent == SQLIntent.QUERY.value, \
            "Should detect QUERY intent for hierarchy analysis, not TABLE"
