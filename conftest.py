# filename: conftest.py

# ============================================================================
# PRINT OVERRIDE - Load first before pytest fixtures
# ============================================================================
from print_override import _print_override
# ============================================================================

import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

# Add project root to Python path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# Optional: Add any pytest fixtures here
import pytest

@pytest.fixture(scope="session")
def project_root():
    """Provide project root path to tests."""
    return Path(__file__).parent


@pytest.fixture(autouse=True)
def mock_sql_connection(monkeypatch):
    """Mock SQL connection test by default for all tests."""
    # Create a mock that succeeds by default
    def mock_test_connection(self, server, database_name):
        return True
    
    # Patch the test_connection method
    from app.database.connection import SQLConnectionFactory
    monkeypatch.setattr(SQLConnectionFactory, "test_connection", mock_test_connection)
    yield
