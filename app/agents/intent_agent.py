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
    
    Callback Handling:
    - If SchemaAgent finds table matching issues, IntentAgent receives callback with available tables
    - Re-analyzes intent based on available tables
    - Maximum 2 retries per request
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
        1. Check for SchemaAgent callback (table matching failure)
        2. If callback: re-run with constraint message
        3. Otherwise: standard detection -> validation
        4. Pattern detection if confidence > 0.95, else LLM validation
        5. Store validated intent and expected tables in state
        """
        start_time = self._start_timing(state, "intent_detection")
        print("\n" + "=" * 60)
        print("[>>] INTENT AGENT START")
        print(f"[>>] Question: {state.question}")
        print(f"[>>] Retry count: {state.intent_validation_retries}/{state.max_intent_retries}")
        
        # Check for SchemaAgent callback (indicates table matching failure)
        has_callback = (
            state.schema_retrieval_warning and 
            "SCHEMA VALIDATION FAILED" in state.schema_retrieval_warning and
            state.intent_validation_retries > 0
        )
        
        if has_callback:
            print(f"[!!] Received callback from SchemaAgent (retry {state.intent_validation_retries})")
            print(f"[>>] Re-analyzing intent based on available tables...")
            state = self._handle_callback(state)
        else:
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
        
        print("[OK] INTENT AGENT END")
        print("=" * 60 + "\n")
        
        self._end_timing(state, "intent_detection", start_time)
        
        return state
    
    def _handle_callback(self, state: SQLAgentState) -> SQLAgentState:
        """
        Handle callback from SchemaAgent when table matching fails.
        Re-analyzes intent based on available tables.
        
        Args:
            state: Current SQLAgentState with callback message
        
        Returns:
            Updated state with new intent/expected_tables
        """
        callback_message = state.schema_retrieval_warning
        
        print(f"\n[>>] Processing callback:\n{callback_message}\n")
        
        # Build re-analysis prompt that includes callback context
        database_catalog = get_database_catalog_text()
        
        # Re-run pattern detection first
        detection_result = self.detector.detect(state.question)
        
        # Build validation prompt with callback context
        constrained_prompt = self._build_constrained_prompt(
            user_question=state.question,
            original_intent=detection_result.intent,
            callback_message=callback_message,
            database_catalog=database_catalog,
            retry_num=state.intent_validation_retries
        )
        
        print(f"[>>] Sending constrained prompt to LLM...")
        
        try:
            llm_response = self.client.generate_completion(constrained_prompt)
            print(f"[>>] LLM Response received ({len(llm_response)} chars)")
            
            # Parse LLM response
            validation_result = IntentResponseParser.parse(llm_response)
            
            if validation_result:
                state.intent = validation_result.validated_intent
                state.expected_tables = validation_result.expected_tables
                print(f"[OK] Callback processing: Updated intent to {validation_result.validated_intent}")
                print(f"[OK] Expected tables: {validation_result.expected_tables}")
            else:
                print(f"[!!] Failed to parse LLM response during callback")
                state.intent = detection_result.intent
                state.expected_tables = []
                
        except Exception as e:
            print(f"[!!] Error during callback processing: {e}")
            state.intent = detection_result.intent
            state.expected_tables = []
        
        return state
    
    def _build_constrained_prompt(
        self,
        user_question: str,
        original_intent: str,
        callback_message: str,
        database_catalog: str,
        retry_num: int
    ) -> str:
        """
        Build LLM prompt for intent re-analysis with table matching constraints.
        
        Args:
            user_question: Original user question
            original_intent: Original detected intent
            callback_message: Message from SchemaAgent with available tables
            database_catalog: Database catalog text
            retry_num: Retry number
        
        Returns:
            Formatted prompt string
        """
        prompt = f"""
RE-ANALYZE USER INTENT BASED ON AVAILABLE TABLES
(Retry {retry_num} of maximum allowed retries)

IMPORTANT CONTEXT:
The database does not have the exact tables mentioned. 
Please re-analyze the intent using the available similar tables shown below.

USER QUESTION:
"{user_question}"

ORIGINAL INTENT DETECTED:
{original_intent}

AVAILABLE TABLES AND FEEDBACK:
{callback_message}

DATABASE CATALOG (for reference):
{database_catalog}

INSTRUCTIONS:
1. Based on the available tables shown above, what is the most likely intended SQL operation?
2. Choose from: QUERY, CREATE, ALTER, DROP, INSERT, UPDATE, DELETE, SCHEMA, STORED_PROCEDURE, FUNCTION, VIEW, UNKNOWN
3. Which of the available/similar tables should be used instead?
4. Respond ONLY with valid JSON in this exact format (no markdown, no code blocks):
{{
    "validated_intent": "INTENT_NAME",
    "confidence": 0.85,
    "expected_tables": ["table1", "table2"],
    "reasoning": "Brief explanation of why this is the correct intent given available tables"
}}

CRITICAL: Provide only the JSON response, nothing else.
"""
        return prompt.strip()