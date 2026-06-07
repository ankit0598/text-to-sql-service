# filename: app/agents/base_agent.py

from abc import ABC, abstractmethod
from app.graph.state import SQLAgentState
import time


class BaseAgent(ABC):
    """
    Abstract base class for all LangGraph agents.
    Provides timing infrastructure.
    """
    
    @abstractmethod
    def execute(self, state: SQLAgentState) -> SQLAgentState:
        """
        Execute agent logic and update state.
        
        Subclasses should call _start_timing() and _end_timing()
        to track execution time.
        """
        pass
    
    def _start_timing(self, state: SQLAgentState, operation: str) -> float:
        """Start timing an operation."""
        start_time = time.perf_counter()
        print(f"[T]  Starting: {operation}")
        return start_time
    
    def _end_timing(
        self, 
        state: SQLAgentState, 
        operation: str, 
        start_time: float
    ):
        """End timing and store in state."""
        end_time = time.perf_counter()
        duration = end_time - start_time
        
        state.timings[operation] = duration
        state.timing_details[operation] = {
            "duration_seconds": round(duration, 3),
            "start_timestamp": start_time,
            "end_timestamp": end_time
        }
        
        print(f"[T]  Completed: {operation} ({duration:.3f}s)")
