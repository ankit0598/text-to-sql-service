# filename: app/clients/mcp_sql_server_client.py

"""
MCP SQL Server client wrapper using LangChain's SQLDatabase.
Fetches complete schema from SQL Server for caching.
Strict error handling with retry logic.
"""

import logging
import time
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)


class MCPSQLServerClient:
    """
    Wrapper around LangChain's SQLDatabase for fetching complete schema.
    Handles connection, schema fetching, and error handling.
    """
    
    MCP_TIMEOUT = 30  # seconds
    MCP_MAX_RETRIES = 2
    
    def __init__(self, connection_string: str):
        """
        Initialize MCP SQL Server client.
        
        Args:
            connection_string: SQL Server connection string
        
        Raises:
            Exception: If connection fails
        """
        self.connection_string = connection_string
        self.db = None
        
        try:
            self._connect()
            logger.info("[MCP] SQL Server client initialized successfully")
        except Exception as e:
            logger.error(f"[MCP] Failed to initialize SQL Server client: {e}")
            raise
    
    def _connect(self):
        """
        Establish connection to SQL Server.
        
        Raises:
            Exception: If connection fails
        """
        try:
            from langchain_community.utilities import SQLDatabase
            
            # Create SQLDatabase instance
            self.db = SQLDatabase.from_uri(self.connection_string)
            logger.info("[MCP] Connected to SQL Server via LangChain SQLDatabase")
        except ImportError:
            logger.error("[MCP] langchain_community not installed. Install: pip install langchain-community")
            raise
        except Exception as e:
            logger.error(f"[MCP] Connection failed: {e}")
            raise
    
    def fetch_all_schema(self) -> Dict[str, Any]:
        """
        Fetch complete database schema from SQL Server.
        Includes tables, columns, indexes, stored procedures, views, foreign keys.
        
        Returns:
            Schema dict with structure:
            {
                "tables": {
                    "table_name": {
                        "columns": [{"name": "col_name", "type": "INT"}],
                        "primary_key": "pk_name",
                        "indexes": [...],
                        "foreign_keys": [...]
                    }
                },
                "views": [...],
                "procedures": [...],
                "foreign_keys": [...]
            }
        
        Raises:
            Exception: If schema fetch fails after retries
        """
        for attempt in range(1, self.MCP_MAX_RETRIES + 1):
            try:
                logger.info(f"[MCP] Fetching schema (attempt {attempt}/{self.MCP_MAX_RETRIES})...")
                
                start_time = time.time()
                
                # Fetch tables
                tables_dict = self._fetch_tables()
                
                # Fetch views
                views_list = self._fetch_views()
                
                # Fetch stored procedures
                procedures_list = self._fetch_procedures()
                
                # Fetch foreign keys
                foreign_keys_list = self._fetch_foreign_keys()
                
                elapsed = time.time() - start_time
                
                if elapsed > self.MCP_TIMEOUT:
                    logger.warning(f"[MCP] Schema fetch took {elapsed:.2f}s (timeout: {self.MCP_TIMEOUT}s)")
                
                schema = {
                    "tables": tables_dict,
                    "views": views_list,
                    "procedures": procedures_list,
                    "foreign_keys": foreign_keys_list,
                    "fetch_time": elapsed
                }
                
                logger.info(f"[MCP] Schema fetched successfully in {elapsed:.2f}s. Tables: {len(tables_dict)}")
                return schema
                
            except Exception as e:
                logger.error(f"[MCP] Attempt {attempt} failed: {e}")
                
                if attempt < self.MCP_MAX_RETRIES:
                    wait_time = 2 ** attempt  # Exponential backoff
                    logger.info(f"[MCP] Retrying in {wait_time}s...")
                    time.sleep(wait_time)
                else:
                    logger.error("[MCP] All retry attempts failed. Raising exception.")
                    raise Exception(f"Failed to fetch schema after {self.MCP_MAX_RETRIES} attempts: {e}")
    
    def _fetch_tables(self) -> Dict[str, Dict]:
        """
        Fetch all tables with columns and metadata.
        
        Returns:
            Dict mapping table names to their schemas
        """
        try:
            tables_dict = {}
            
            # Get all table names
            table_names = self.db.get_usable_table_names()
            logger.info(f"[MCP] Found {len(table_names)} tables")
            
            for table_name in table_names:
                try:
                    # Get table info (columns, types, etc.)
                    table_info = self.db.get_table_info(table_names=[table_name])
                    
                    # Parse columns
                    columns = self._parse_table_columns(table_info)
                    
                    tables_dict[table_name] = {
                        "columns": columns,
                        "raw_info": table_info
                    }
                except Exception as e:
                    logger.warning(f"[MCP] Failed to fetch info for table {table_name}: {e}")
                    continue
            
            return tables_dict
        
        except Exception as e:
            logger.error(f"[MCP] Failed to fetch tables: {e}")
            raise
    
    def _fetch_views(self) -> List[str]:
        """
        Fetch list of views.
        
        Returns:
            List of view names
        """
        try:
            # SQL Server system query to get views
            query = """
            SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES 
            WHERE TABLE_TYPE = 'VIEW'
            """
            
            result = self.db.run(query)
            views = [row.strip() for row in result.split('\n') if row.strip()]
            
            logger.info(f"[MCP] Found {len(views)} views")
            return views
        
        except Exception as e:
            logger.warning(f"[MCP] Failed to fetch views: {e}")
            return []
    
    def _fetch_procedures(self) -> List[str]:
        """
        Fetch list of stored procedures.
        
        Returns:
            List of procedure names
        """
        try:
            # SQL Server system query to get stored procedures
            query = """
            SELECT ROUTINE_NAME FROM INFORMATION_SCHEMA.ROUTINES 
            WHERE ROUTINE_TYPE = 'PROCEDURE'
            """
            
            result = self.db.run(query)
            procedures = [row.strip() for row in result.split('\n') if row.strip()]
            
            logger.info(f"[MCP] Found {len(procedures)} stored procedures")
            return procedures
        
        except Exception as e:
            logger.warning(f"[MCP] Failed to fetch procedures: {e}")
            return []
    
    def _fetch_foreign_keys(self) -> List[str]:
        """
        Fetch foreign key relationships.
        
        Returns:
            List of FK relationships in format "table1.column1 -> table2.column2"
        """
        try:
            # SQL Server system query to get foreign keys
            query = """
            SELECT 
                OBJECT_NAME(fk.parent_object_id) AS parent_table,
                COL_NAME(fk.parent_object_id, fkc.parent_column_id) AS parent_column,
                OBJECT_NAME(fk.referenced_object_id) AS referenced_table,
                COL_NAME(fk.referenced_object_id, fkc.referenced_column_id) AS referenced_column
            FROM sys.foreign_keys AS fk
            INNER JOIN sys.foreign_key_columns AS fkc 
                ON fk.object_id = fkc.constraint_object_id
            """
            
            result = self.db.run(query)
            
            # Format as "table.column -> table.column"
            foreign_keys = []
            for line in result.split('\n'):
                if line.strip():
                    parts = line.split()
                    if len(parts) >= 4:
                        fk_str = f"{parts[0]}.{parts[1]} -> {parts[2]}.{parts[3]}"
                        foreign_keys.append(fk_str)
            
            logger.info(f"[MCP] Found {len(foreign_keys)} foreign key relationships")
            return foreign_keys
        
        except Exception as e:
            logger.warning(f"[MCP] Failed to fetch foreign keys: {e}")
            return []
    
    def _parse_table_columns(self, table_info: str) -> List[Dict]:
        """
        Parse table info string to extract columns.
        
        Args:
            table_info: Raw table info from SQLDatabase
        
        Returns:
            List of column dicts with name, type, etc.
        """
        try:
            columns = []
            
            # Parse column definitions from table_info
            for line in table_info.split('\n'):
                line = line.strip()
                if not line or line.startswith('**'):
                    continue
                
                # Simple parsing: "column_name (TYPE)" format
                if '(' in line and ')' in line:
                    col_name = line.split('(')[0].strip()
                    col_type = line.split('(')[1].split(')')[0].strip()
                    
                    columns.append({
                        "name": col_name,
                        "type": col_type
                    })
            
            return columns
        
        except Exception as e:
            logger.warning(f"[MCP] Error parsing table columns: {e}")
            return []
    
    def close(self):
        """Close database connection."""
        try:
            if self.db:
                logger.info("[MCP] Closing SQL Server connection")
                # SQLDatabase doesn't have explicit close, but clean up references
                self.db = None
        except Exception as e:
            logger.error(f"[MCP] Error closing connection: {e}")
