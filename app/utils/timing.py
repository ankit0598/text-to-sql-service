# filename: app/utils/timing.py

import time
import functools
from typing import Callable, Any
from datetime import datetime


class Timer:
    """Context manager and decorator for timing operations."""
    
    def __init__(self, name: str = "operation"):
        self.name = name
        self.start_time = None
        self.end_time = None
        self.duration = None
    
    def __enter__(self):
        self.start_time = time.perf_counter()
        return self
    
    def __exit__(self, *args):
        self.end_time = time.perf_counter()
        self.duration = self.end_time - self.start_time
        print(f"⏱️  {self.name}: {self.duration:.3f}s")
    
    def get_duration(self) -> float:
        """Get duration in seconds."""
        return self.duration if self.duration else 0.0


def timed(operation_name: str = None):
    """
    Decorator to time function execution and store in state.
    
    Usage:
        @timed("schema_retrieval")
        def execute(self, state):
            # ... agent logic ...
            return state
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            # Extract state from args (assumes state is first arg after self)
            state = args[1] if len(args) > 1 else kwargs.get('state')
            
            # Determine operation name
            name = operation_name or func.__name__
            
            # Time the execution
            start_time = time.perf_counter()
            result = func(*args, **kwargs)
            end_time = time.perf_counter()
            duration = end_time - start_time
            
            # Store timing in state if available
            if state and hasattr(state, 'timings'):
                state.timings[name] = duration
                state.timing_details[name] = {
                    "duration_seconds": round(duration, 3),
                    "start_time": datetime.fromtimestamp(start_time).isoformat(),
                    "end_time": datetime.fromtimestamp(end_time).isoformat()
                }
            
            print(f"⏱️  {name}: {duration:.3f}s")
            
            return result
        return wrapper
    return decorator


class TimingCollector:
    """Centralized timing collection for graph execution."""
    
    def __init__(self):
        self.timings = {}
        self.total_start = None
        self.total_end = None
    
    def start_total(self):
        """Start total execution timer."""
        self.total_start = time.perf_counter()
    
    def end_total(self):
        """End total execution timer."""
        self.total_end = time.perf_counter()
        self.timings['total_execution'] = self.total_end - self.total_start
    
    def add_timing(self, operation: str, duration: float):
        """Add timing for a specific operation."""
        self.timings[operation] = duration
    
    def get_summary(self) -> dict:
        """Get timing summary with percentages."""
        if not self.timings:
            return {}
        
        total = self.timings.get('total_execution', sum(self.timings.values()))
        
        summary = {
            "total_seconds": round(total, 3),
            "breakdown": {}
        }
        
        for operation, duration in self.timings.items():
            if operation != 'total_execution':
                percentage = (duration / total * 100) if total > 0 else 0
                summary["breakdown"][operation] = {
                    "seconds": round(duration, 3),
                    "percentage": round(percentage, 1)
                }
        
        return summary
