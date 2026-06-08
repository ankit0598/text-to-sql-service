#!/usr/bin/env python
import subprocess
import sys

result = subprocess.run(
    [sys.executable, "-m", "pytest", "tests/test_intent_schema_agent_flow.py", "-v", "--tb=short"],
    capture_output=False,
    text=True
)

sys.exit(result.returncode)
