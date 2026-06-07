from app.validators.intent_detector import IntentDetector
from app.utils.intent_response_parser import IntentResponseParser
from app.prompts.intent_validation_prompt import build_intent_validation_prompt
from app.utils.database_catalog_module import get_database_catalog_text
from app.graph.state import SQLAgentState
from app.agents.base_agent import BaseAgent
from app.clients.azure_openai_client import AzureOpenAIClient
import time

class IntentAgent(BaseAgent):
    """
    Determines the SQL artifact intent from a user's natural language request and expected table and column involvement.
    Examples:
    - Show top customers  -> Query
    - Create customer table -> Create
    - Create onboarding procedure -> STORED_PROCEDURE
    Returns:
    Updated graph state containing detected intent.
    """
    def __init__(self):
        self.detector = IntentDetector()
        self.client = AzureOpenAIClient()


    def execute(
            self,
            state: SQLAgentState
    ) -> SQLAgentState:
        """
        Execute intent detection and validation.
        
        Flow:
        1. Use pattern-based detector to identify intent
        2. If confidence > 0.95: skip LLM, use pattern result
        3. If confidence <= 0.95: call LLM for validation
        4. Store validated intent and expected tables in state
        """
        start_time = self._start_timing(state, "intent_detection")
        print("\n" + "=" * 60)
        print("[>>] INTENT AGENT START")
        print(f"[>>] Question: {state.question}")
        
        # Step 1: Detect intent using pattern matching
        detection_result = self.detector.detect(state.question)
        print(f"[>>] Pattern detection: {detection_result.intent} (confidence: {detection_result.confidence:.2f})")
        print(f"[>>] Reason: {detection_result.reason}")
        
        # Step 2: Decide whether to skip LLM or validate with LLM
        if detection_result.confidence > 0.95:
            # High confidence pattern match - trust it
            state.intent = detection_result.intent
            state.expected_tables = []  # Pattern matches don't extract tables
            print(f"[>>] Skipped LLM validation (confidence > 0.95)")
        else:
            # Lower confidence - call LLM for validation
            print(f"[>>] Calling LLM for intent validation (confidence {detection_result.confidence:.2f} <= 0.95)")
            
            # Build validation prompt with database catalog
            database_catalog = get_database_catalog_text()
            
            validation_prompt = build_intent_validation_prompt(
                detected_intent=detection_result.intent,
                detection_reason=detection_result.reason,
                detection_confidence=detection_result.confidence,
                user_question=state.question,
                database_catalog=database_catalog
            )
            
            # Call LLM for validation
            try:
                llm_response = self.client.generate_completion(validation_prompt)
                print(f"[>>] LLM Response received ({len(llm_response)} chars)")
                
                # Parse LLM response
                validation_result = IntentResponseParser.parse(llm_response)
                
                if validation_result:
                    # Validated intent from LLM
                    state.intent = validation_result.validated_intent
                    state.expected_tables = validation_result.expected_tables
                    
                    if validation_result.llm_corrected:
                        print(f"[>>] LLM corrected intent: {detection_result.intent} → {validation_result.validated_intent}")
                    else:
                        print(f"[>>] LLM confirmed intent: {validation_result.validated_intent}")
                    print(f"[>>] Expected tables: {validation_result.expected_tables}")
                else:
                    # Parse failed - fallback to pattern result
                    print(f"[!!] LLM response parse failed. Using pattern match fallback.")
                    state.intent = detection_result.intent
                    state.expected_tables = []
                    
            except Exception as e:
                print(f"[!!] LLM validation error: {e}")
                state.intent = detection_result.intent
                state.expected_tables = []
        
        print("[>>] INTENT AGENT END")
        print("=" * 60 + "\n")
        
        self._end_timing(state, "intent_detection", start_time)
        
        return state