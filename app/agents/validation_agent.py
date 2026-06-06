# filename: app/agents/validation_agent.py

from app.agents.base_agent import BaseAgent
from app.graph.state import SQLAgentState
from app.validators.sql_validator import SQLValidator
from app.validators.sql_type_detector import SQLTypeDetector
from app.validators.risk_assessor import RiskAssessor
from app.utils.sql_parser import SQLParser
import time


class ValidationAgent(BaseAgent):
    """
    Validates generated SQL with alias-aware schema validation.
    """
    def __init__(self):
        self.validator = SQLValidator()

    def execute(self, state: SQLAgentState) -> SQLAgentState:
        start_time = self._start_timing(state, "validation")
        
        print("\n" + "=" * 60)
        print("VALIDATION AGENT START (ALIAS-AWARE)")
        print("SQL TO VALIDATE:")
        print(state.generated_sql)
        
        # Time schema validation (now alias-aware)
        schema_val_start = time.perf_counter()
        result = self.validator.validate(
            database_name=state.database_name,
            sql=state.generated_sql
        )
        schema_val_duration = time.perf_counter() - schema_val_start
        state.timings["schema_validation"] = schema_val_duration

        # Set validation results
        state.validation_passed = result.is_valid
        state.validation_message = result.message
        
        # Store separate syntax/schema validity if available
        if result.syntax_valid is not None:
            state.syntax_valid = result.syntax_valid
        if result.schema_valid is not None:
            state.schema_valid = result.schema_valid

        # Time metadata extraction
        metadata_start = time.perf_counter()
        
        state.sql_type = SQLTypeDetector.detect(state.generated_sql)
        state.risk_level = RiskAssessor.assess(state.sql_type)
        
        # Extract tables and columns if SQL is syntactically valid
        try:
            state.tables_used = SQLParser.extract_tables(state.generated_sql)
            state.columns_used = SQLParser.extract_columns(state.generated_sql)
        except Exception:
            state.tables_used = []
            state.columns_used = []
        
        metadata_duration = time.perf_counter() - metadata_start
        state.timings["metadata_extraction"] = metadata_duration
        
        # Keep is_valid in sync with validation_passed
        state.is_valid = state.validation_passed

        print(f"\nAlias-aware schema validation: {schema_val_duration:.3f}s")
        print(f"Metadata extraction: {metadata_duration:.3f}s")
        print(f"Validation Result: {state.validation_passed}")
        print(f"Message: {state.validation_message}")
        print(f"SQL Type: {state.sql_type}")
        print(f"Risk Level: {state.risk_level}")
        print("VALIDATION AGENT END")
        print("=" * 60)

        self._end_timing(state, "validation", start_time)

        return state
