# filename: app/agents/schema_agent.py

from app.agents.base_agent import BaseAgent
from app.graph.state import SQLAgentState
from app.services.schema_cache_service import SchemaCacheService
from app.utils.schema_similarity_matcher import SchemaSimilarityMatcher
import time
import logging

logger = logging.getLogger(__name__)


class SchemaAgent(BaseAgent):
    """
    Enhanced schema retrieval using MCP-cached schema from SQL Server.
    
    Flow:
    1. Validate expected_tables from IntentAgent against cached schema
    2. If all found: use directly
    3. If missing: find similar tables via Keyword Matching + FK Traversal
    4. If no matches: callback to IntentAgent for re-analysis (max 2 retries)
    5. Return complete schema context for SQL generation
    
    Target: 95%+ accuracy in table/column matching.
    """

    def __init__(self):
        self.cache = SchemaCacheService.get_instance()
        self.matcher = SchemaSimilarityMatcher
        self.min_schema_length = 50

    def execute(self, state: SQLAgentState) -> SQLAgentState:
        start_time = self._start_timing(state, "schema_retrieval")
        
        print("\n" + "=" * 60)
        print("[>>] SCHEMA AGENT START")
        print(f"[>>] Database: {state.database_name}")
        print(f"[>>] Expected Tables (from Intent): {state.expected_tables}")
        print(f"[>>] Question: {state.question}")
        
        retrieval_start = time.perf_counter()
        
        # Step 1: Check if schema is cached
        cached_schema = self.cache.get_schema(state.database_name)
        if not cached_schema:
            print(f"[!!] ERROR: No cached schema for database: {state.database_name}")
            print("[!!] Please connect to database first via /databases/connect endpoint")
            state.schema_context = ""
            state.schema_source = "none"
            state.schema_retrieval_warning = "CRITICAL: Schema not cached. Please reconnect database."
            self._end_timing(state, "schema_retrieval", start_time)
            return state
        
        print(f"[T]  Schema cache hit for database: {state.database_name}")
        state.schema_cache_hit = True
        
        # Step 2: Validate expected tables against cache
        validation_result = self._validate_tables(state)
        state.schema_validation_result = validation_result
        
        print(f"\n[>>] VALIDATION RESULT:")
        print(f"[>>]   All tables found: {validation_result['all_found']}")
        print(f"[>>]   Matched tables: {validation_result['matched_tables']}")
        if validation_result['missing_tables']:
            print(f"[>>]   Missing tables: {validation_result['missing_tables']}")
        
        # Step 3: Determine which tables to use
        if validation_result['all_found']:
            # All expected tables found - use directly
            finalized_tables = state.expected_tables
            match_method = "direct_match"
            print(f"[OK] All expected tables found in cache")
            
        else:
            # Some tables missing - find similar
            print(f"[!!] Some tables not found. Finding similar tables...")
            similar_result = self._find_similar_and_related(state, validation_result['missing_tables'])
            
            if similar_result['found_similar']:
                finalized_tables = validation_result['matched_tables'] + similar_result['similar_tables']
                match_method = similar_result['method']
                print(f"[OK] Found similar tables via {similar_result['method']}")
                
            else:
                # No similar tables found - callback to IntentAgent
                print(f"[!!] No similar tables found. Callback to IntentAgent for re-analysis")
                state = self._callback_to_intent_agent(state, validation_result)
                self._end_timing(state, "schema_retrieval", start_time)
                return state
        
        state.finalized_tables = finalized_tables
        
        # Step 4: Build schema context from finalized tables
        schema_context = self._build_schema_context(state.database_name, finalized_tables)
        
        retrieval_duration = time.perf_counter() - retrieval_start
        state.timings["schema_retrieval_query"] = retrieval_duration
        
        # Step 5: Validate schema context
        retrieval_warning = None
        if len(schema_context.strip()) < self.min_schema_length:
            retrieval_warning = f"WARNING: Schema context too short ({len(schema_context)} chars)"
            print(f"[!!] {retrieval_warning}")
        
        state.schema_context = schema_context
        state.schema_source = "mcp_cache"
        state.schema_retrieval_doc_count = len(finalized_tables)
        state.schema_retrieval_warning = retrieval_warning
        
        # Final logging
        print(f"\n{'=' * 60}")
        print("[>>] SCHEMA CONTEXT PREPARED")
        print(f"{'=' * 60}")
        print(f"[T]  Total tables: {len(finalized_tables)}")
        print(f"[T]  Retrieval time: {retrieval_duration:.3f}s")
        print(f"[T]  Schema length: {len(schema_context)} characters")
        print(f"[>>] Schema Source: {state.schema_source}")
        print(f"[>>] Cache Hit: {state.schema_cache_hit}")
        
        if schema_context:
            print(f"\n[>>] SCHEMA:\n{schema_context[:500]}..." if len(schema_context) > 500 else f"\n[>>] SCHEMA:\n{schema_context}")
        else:
            print(f"\n[!!] EMPTY SCHEMA CONTEXT - SQL GENERATION WILL LIKELY FAIL")
        
        print(f"{'=' * 60}\n")
        print("[OK] SCHEMA AGENT END")
        print("=" * 60)
        
        self._end_timing(state, "schema_retrieval", start_time)
        return state
    
    def _validate_tables(self, state: SQLAgentState) -> dict:
        """
        Validate which expected tables exist in cached schema.
        
        Returns:
            {
                "all_found": bool,
                "matched_tables": [...],
                "missing_tables": [...]
            }
        """
        if not state.expected_tables:
            return {
                "all_found": True,
                "matched_tables": [],
                "missing_tables": []
            }
        
        existing, missing = self.cache.validate_tables_exist(state.database_name, state.expected_tables)
        
        return {
            "all_found": len(missing) == 0,
            "matched_tables": existing,
            "missing_tables": missing
        }
    
    def _find_similar_and_related(self, state: SQLAgentState, missing_tables: list) -> dict:
        """
        Find similar/related tables for missing tables using:
        1. Keyword Matching (Jaro-Winkler + Cosine similarity)
        2. FK Traversal (1-hop)
        
        Returns:
            {
                "found_similar": bool,
                "similar_tables": [...],
                "method": "keyword_matching" | "fk_traversal" | "combined"
            }
        """
        similar_tables = []
        best_methods = []
        
        for missing_table in missing_tables:
            # Method 1: Keyword Matching
            best_match, score, method = self.cache.find_best_table_match(state.database_name, missing_table)
            
            if best_match and score >= self.matcher.COMBINED_THRESHOLD:
                similar_tables.append(best_match)
                best_methods.append("keyword_matching")
                print(f"[OK]   Found '{missing_table}' → '{best_match}' (score: {score:.2f})")
                continue
            
            # Method 2: FK Traversal (1-hop)
            # Try with closest keyword match first
            if best_match:
                related = self.cache.traverse_fk_one_hop(state.database_name, best_match)
                if related:
                    # Use the closest match as base and add related tables
                    similar_tables.append(best_match)
                    similar_tables.extend(related)
                    best_methods.append("fk_traversal")
                    print(f"[OK]   Found '{missing_table}' → '{best_match}' + {len(related)} related via FK")
                    continue
            
            # No match found
            print(f"[!!]   No match for '{missing_table}'")
        
        found = len(similar_tables) > 0
        method = "combined" if ("keyword_matching" in best_methods and "fk_traversal" in best_methods) else (best_methods[0] if best_methods else "none")
        
        return {
            "found_similar": found,
            "similar_tables": list(set(similar_tables)),  # Remove duplicates
            "method": method
        }
    
    def _build_schema_context(self, database_id: str, table_names: list) -> str:
        """
        Build formatted schema context from table names.
        Includes columns, indexes, foreign keys, etc.
        
        Returns:
            Formatted schema string for LLM
        """
        schema_parts = []
        
        for table_name in table_names:
            table_schema = self.cache.get_table_schema(database_id, table_name)
            if not table_schema:
                continue
            
            # Format table definition
            table_def = f"TABLE: {table_name}\n"
            
            # Add columns
            if "columns" in table_schema:
                table_def += "  COLUMNS:\n"
                for col in table_schema["columns"]:
                    col_name = col.get("name", "unknown")
                    col_type = col.get("type", "unknown")
                    table_def += f"    - {col_name} ({col_type})\n"
            
            # Add raw info if available
            if "raw_info" in table_schema:
                table_def += f"  {table_schema['raw_info']}\n"
            
            schema_parts.append(table_def)
        
        return "\n".join(schema_parts)
    
    def _callback_to_intent_agent(self, state: SQLAgentState, validation_result: dict) -> SQLAgentState:
        """
        Callback to IntentAgent for re-analysis when tables not found.
        Provides detailed feedback about available tables.
        
        Max retries: 2
        """
        state.intent_validation_retries += 1
        
        if state.intent_validation_retries > state.max_intent_retries:
            print(f"[!!] Max retries ({state.max_intent_retries}) exceeded")
            state.schema_context = ""
            state.schema_retrieval_warning = "ERROR: Could not find matching tables after max retries"
            return state
        
        # Build detailed callback message
        all_tables = self.cache.get_all_tables(state.database_name)
        similar_for_each = {}
        
        for missing_table in validation_result['missing_tables']:
            similar = self.cache.find_similar_tables(state.database_name, missing_table, min_score=0.70)
            if similar:
                similar_for_each[missing_table] = similar
        
        callback_message = self._build_callback_message(
            validation_result['missing_tables'],
            similar_for_each,
            all_tables,
            state.intent_validation_retries
        )
        
        print(f"\n[>>] INTENT VALIDATION CALLBACK (Retry {state.intent_validation_retries}/{state.max_intent_retries})")
        print(callback_message)
        
        # Store callback message in state for IntentAgent to read
        state.schema_retrieval_warning = callback_message
        
        # Mark that we need to re-run IntentAgent
        # (In actual graph, this would be a conditional routing decision)
        state.schema_context = ""
        
        # Return state indicating IntentAgent needs to run again
        return state
    
    def _build_callback_message(self, missing_tables: list, similar_for_each: dict, all_tables: list, retry_num: int) -> str:
        """
        Build detailed callback message for IntentAgent.
        """
        msg = f"""
{"="*70}
SCHEMA VALIDATION FAILED - INTENT RE-ANALYSIS NEEDED (Retry {retry_num})
{"="*70}

TABLES NOT FOUND IN DATABASE:
  You mentioned: {', '.join(missing_tables)}

SIMILAR TABLES AVAILABLE:
"""
        for missing, similar_list in similar_for_each.items():
            msg += f"\n  For '{missing}':\n"
            for table_name, score in similar_list[:3]:  # Top 3 matches
                msg += f"    - {table_name} (similarity: {score:.2f})\n"
        
        msg += f"""
ALL AVAILABLE TABLES IN DATABASE:
  {', '.join(all_tables[:20])}  {'...' if len(all_tables) > 20 else ''}

PLEASE ANALYZE INTENT AGAIN BASED ON AVAILABLE TABLES.
If needed, use the similar tables suggested above.
{"="*70}
"""
        return msg

