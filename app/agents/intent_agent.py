from app.validators.intent_detector import (IntentDetector)
from app.graph.state import SQLAgentState
from app.agents.base_agent import BaseAgent

class IntentAgent(BaseAgent):
    """
    Determines the SQL artifact intent from a user's natural language request.
    Examples:
    - Show top customers  -> QUERY
    - Create customer table -> TABLE
    - Create onboarding procedure -> STORED_PROCEDURE
    Returns:
    Updated graph state containing detected intent.
    """
    def __init__(self):
        self.detector = IntentDetector()

    def execute(
            self,
            state: SQLAgentState
    ) -> SQLAgentState:
        
        start_time = self._start_timing(state, "intent_detection")
        print("\n" + "=" * 60)
        print("INTENT AGENT START")
        print("question: ", state.question)

        intent = self.detector.detect(state.question)

        state.intent = intent.value

        print("Detected Intent:",state.intent)
        print("INTENT AGENT END")
        print("=" * 60)

        self._end_timing(state, "intent_detection", start_time)


        return state