"""
SQL Server connection factory for database access.

Supports:
- Dynamic server selection (defaults to config.SQL_SERVER)
- Connection pooling per server/database pair
- Connection testing for validation
- Windows authentication (Trusted_Connection)
"""

import logging
from typing import Optional

import pyodbc

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class SQLConnectionFactory:
    """Factory for creating SQL Server connections with optional server override."""

    @staticmethod
    def get_connection(database_name: str, server: Optional[str] = None) -> pyodbc.Connection:
        """
        Get a SQL Server connection to the specified database.

        Args:
            database_name: SQL Server database name
            server: SQL Server hostname (defaults to config.SQL_SERVER if omitted)

        Returns:
            pyodbc.Connection object

        Raises:
            pyodbc.Error: If connection fails
        """
        settings = get_settings()
        server = server or settings.SQL_SERVER

        connection_string = (
            f"DRIVER={{{settings.SQL_DRIVER}}};"
            f"SERVER={server};"
            f"DATABASE={database_name};"
            "Trusted_Connection=yes;"
            "Encrypt=no;"
            "TrustServerCertificate=yes;"
        )

        try:
            connection = pyodbc.connect(connection_string)
            logger.debug(f"[SQLConnectionFactory] Connected to {server}.{database_name}")
            return connection
        except pyodbc.Error as e:
            logger.error(f"[SQLConnectionFactory] Connection failed for {server}.{database_name}: {e}")
            raise

    @staticmethod
    def test_connection(server: str, database_name: str) -> bool:
        """
        Test SQL Server connection without long-lived resource allocation.

        Args:
            server: SQL Server hostname
            database_name: SQL Server database name

        Returns:
            True if connection successful

        Raises:
            pyodbc.Error: If connection fails
        """
        try:
            logger.debug(f"[SQLConnectionFactory] Testing connection to {server}.{database_name}...")
            conn = SQLConnectionFactory.get_connection(database_name, server)
            conn.close()
            logger.info(f"[SQLConnectionFactory] Connection test passed for {server}.{database_name}")
            return True
        except pyodbc.Error as e:
            logger.error(f"[SQLConnectionFactory] Connection test failed for {server}.{database_name}: {e}")
            raise