# filename: app/agents/schema_agent.py

from app.agents.base_agent import BaseAgent
from app.graph.state import SQLAgentState
from app.retrievers.hybrid_schema_retriever import HybridSchemaRetriever
import time


class SchemaAgent(BaseAgent):
    """
    Retrieves relevant schema context using three-layer hybrid retrieval
    (keyword matching -> FK graph traversal -> LLM fallback).
    Includes comprehensive diagnostics and fail-safe behavior.
    """

    def __init__(self):
        self.retriever = HybridSchemaRetriever()
        self.min_schema_length = 50  # Minimum expected schema context length
        self.min_documents = 1  # Minimum number of documents expected
    
    def execute(self, state: SQLAgentState) -> SQLAgentState:
        start_time = self._start_timing(state, "schema_retrieval")
        
        print("\n" + "=" * 60)
        print("SCHEMA RETRIEVAL AGENT START")
        print(f"Database: {state.database_name}")
        print(f"Question: {state.question}")
        
        # Time schema retrieval
        retrieval_start = time.perf_counter()
        
        # Retrieve relevant schema documents
        retrieved_documents = self.retriever.retrieve(
            database_name=state.database_name,
            question=state.question
        )
        
        retrieval_duration = time.perf_counter() - retrieval_start
        state.timings["schema_retrieval_query"] = retrieval_duration
        
        # CRITICAL: Diagnostic logging
        print(f"\n{'=' * 60}")
        print("SCHEMA RETRIEVAL DIAGNOSTICS")
        print(f"{'=' * 60}")
        print(f"Documents Retrieved: {len(retrieved_documents)}")
        
        if retrieved_documents:
            for i, doc in enumerate(retrieved_documents[:3]):  # Show first 3
                print(f"\n--- Document {i+1} ---")
                print(f"Length: {len(doc)} characters")
                print(f"Preview (first 200 chars):\n{doc[:200]}...")
        else:
            print("⚠️  WARNING: No documents retrieved!")
        
        print(f"{'=' * 60}\n")
        
        # Combine into context
        schema_context = "\n\n".join(retrieved_documents)
        
        # CRITICAL: Validate retrieval success
        retrieval_warning = None
        
        if len(retrieved_documents) == 0:
            retrieval_warning = "CRITICAL: Schema retrieval returned zero documents"
            print(f"\n❌ {retrieval_warning}")
            
        elif len(schema_context.strip()) < self.min_schema_length:
            retrieval_warning = f"WARNING: Retrieved schema is too short ({len(schema_context)} chars)"
            print(f"\n⚠️  {retrieval_warning}")
        
        # Store retrieval metadata
        state.schema_context = schema_context
        state.schema_retrieval_doc_count = len(retrieved_documents)
        state.schema_retrieval_warning = retrieval_warning
        
        print(f"\n{'=' * 60}")
        print("FINAL SCHEMA CONTEXT")
        print(f"{'=' * 60}")
        print(f"Total Length: {len(schema_context)} characters")
        print(f"Document Count: {len(retrieved_documents)}")
        
        if schema_context:
            print(f"\nFull Schema Context:\n{schema_context}")
        else:
            print("\n❌ EMPTY SCHEMA CONTEXT - SQL GENERATION WILL LIKELY FAIL")
        
        print(f"{'=' * 60}\n")
        
        print(f"Schema retrieval query: {retrieval_duration:.3f}s")
        print("SCHEMA RETRIEVAL AGENT END")
        print("=" * 60)
        
        self._end_timing(state, "schema_retrieval", start_time)
        
        return state
