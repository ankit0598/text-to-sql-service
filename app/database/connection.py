"""
SQL Server connection factory for database access.

Supports:
- Dynamic server selection (defaults to config.SQL_SERVER)
- Connection pooling per server/database pair
- Connection testing for validation
- Dual authentication: Windows auth (local) + SQL Server auth (cloud/Render)
"""

import logging
from typing import Optional

import pyodbc

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class SQLConnectionFactory:
    """
    Factory for creating SQL Server connections with automatic auth detection.
    
    Supports both:
    - Windows authentication (local development)
    - SQL Server authentication (cloud/Render deployment)
    """

    @staticmethod
    def get_connection(database_name: str, server: Optional[str] = None) -> pyodbc.Connection:
        """
        Get a SQL Server connection with automatic auth detection.
        
        Tries Windows auth first (local dev), falls back to SQL auth (cloud/Render).

        Args:
            database_name: SQL Server database name
            server: SQL Server hostname (defaults to config.SQL_SERVER if omitted)

        Returns:
            pyodbc.Connection object

        Raises:
            ConnectionError: If both auth methods fail
        """
        settings = get_settings()
        server = server or settings.SQL_SERVER

        # Try 1: Windows authentication (local development)
        try:
            logger.debug(f"[SQLConnectionFactory] Attempting Windows auth for {server}.{database_name}...")
            connection_string = (
                f"DRIVER={{{settings.SQL_DRIVER}}};"
                f"SERVER={server};"
                f"DATABASE={database_name};"
                "Trusted_Connection=yes;"
                "Encrypt=no;"
                "TrustServerCertificate=yes;"
            )
            connection = pyodbc.connect(connection_string, timeout=10)
            logger.info(f"[SQLConnectionFactory] Connected via Windows auth to {server}.{database_name}")
            return connection
        except Exception as e:
            windows_error = str(e)
            logger.debug(f"[SQLConnectionFactory] Windows auth failed: {e}")

        # Try 2: SQL Server authentication (cloud/Render) - only if credentials provided
        sql_user = getattr(settings, 'SQL_SERVER_USERNAME', None)
        sql_pass = getattr(settings, 'SQL_SERVER_PASSWORD', None)
        
        if sql_user and sql_pass:
            try:
                logger.debug(f"[SQLConnectionFactory] Attempting SQL auth for {server}.{database_name}...")
                connection_string = (
                    f"DRIVER={{{settings.SQL_DRIVER}}};"
                    f"SERVER={server};"
                    f"DATABASE={database_name};"
                    f"UID={sql_user};"
                    f"PWD={sql_pass};"
                    "Encrypt=yes;"
                    "TrustServerCertificate=no;"
                )
                connection = pyodbc.connect(connection_string, timeout=10)
                logger.info(f"[SQLConnectionFactory] Connected via SQL auth to {server}.{database_name}")
                return connection
            except Exception as e:
                logger.error(f"[SQLConnectionFactory] SQL auth failed: {e}")
                raise ConnectionError(f"Connection failed for {server}.{database_name}: {str(e)}")
        else:
            # No SQL credentials provided, so Windows auth was only option
            logger.error(f"[SQLConnectionFactory] Windows auth failed and no SQL credentials provided")
            raise ConnectionError(f"Connection failed for {server}.{database_name}: {windows_error}")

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
            ConnectionError: If both auth methods fail
        """
        try:
            logger.debug(f"[SQLConnectionFactory] Testing connection to {server}.{database_name}...")
            conn = SQLConnectionFactory.get_connection(database_name, server)
            conn.close()
            logger.info(f"[SQLConnectionFactory] Connection test passed for {server}.{database_name}")
            return True
        except Exception as e:
            logger.error(f"[SQLConnectionFactory] Connection test failed for {server}.{database_name}: {e}")
            raise ConnectionError(f"Connection test failed: {str(e)}") from e