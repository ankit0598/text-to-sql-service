# filename: app/database/schema_repository.py

from collections import defaultdict
from typing import Optional

from app.models.schema_models import DatabaseSchema, TableInfo, ColumnInfo
from app.database.connection import SQLConnectionFactory
from app.core.config import get_settings


class SchemaRepository:
    """Repository for retrieving database schema information."""
    
    def get_schema(self, database_name: str, server: Optional[str] = None) -> DatabaseSchema:
        """
        Get schema with foreign key relationships.
        
        Args:
            database_name: SQL Server database name
            server: SQL Server hostname (defaults to config.SQL_SERVER if omitted)
        
        Returns:
            DatabaseSchema object with all tables and columns
        """
        settings = get_settings()
        server = server or settings.SQL_SERVER
        
        # Query 1: Get columns
        columns_query = """
            SELECT 
                TABLE_NAME,
                COLUMN_NAME,
                DATA_TYPE
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = 'dbo'
            ORDER BY TABLE_NAME, ORDINAL_POSITION
        """
        
        # Query 2: Get foreign keys
        fk_query = """
            SELECT 
                fk.name AS FK_NAME,
                tp.name AS TABLE_NAME,
                cp.name AS COLUMN_NAME,
                tr.name AS REFERENCED_TABLE,
                cr.name AS REFERENCED_COLUMN
            FROM sys.foreign_keys fk
            INNER JOIN sys.tables tp ON fk.parent_object_id = tp.object_id
            INNER JOIN sys.tables tr ON fk.referenced_object_id = tr.object_id
            INNER JOIN sys.foreign_key_columns fkc ON fk.object_id = fkc.constraint_object_id
            INNER JOIN sys.columns cp ON fkc.parent_column_id = cp.column_id AND fkc.parent_object_id = cp.object_id
            INNER JOIN sys.columns cr ON fkc.referenced_column_id = cr.column_id AND fkc.referenced_object_id = cr.object_id
        """
        
        conn = SQLConnectionFactory.get_connection(database_name, server)
        cursor = conn.cursor()
        
        # Fetch columns
        cursor.execute(columns_query)
        column_rows = cursor.fetchall()
        
        # Fetch foreign keys
        cursor.execute(fk_query)
        fk_rows = cursor.fetchall()
        
        conn.close()
        
        # Build foreign key map
        foreign_keys = {}
        for row in fk_rows:
            table_col = f"{row.TABLE_NAME}.{row.COLUMN_NAME}"
            foreign_keys[table_col] = f"{row.REFERENCED_TABLE}.{row.REFERENCED_COLUMN}"
        
        # Build tables with FK info
        tables_dict = defaultdict(list)
        for row in column_rows:
            table_col = f"{row.TABLE_NAME}.{row.COLUMN_NAME}"
            fk_ref = foreign_keys.get(table_col, None)
            
            tables_dict[row.TABLE_NAME].append(
                ColumnInfo(
                    column_name=row.COLUMN_NAME,
                    data_type=row.DATA_TYPE,
                    foreign_key_ref=fk_ref
                )
            )
        
        # Build tables
        tables = []
        for table_name, columns in tables_dict.items():
            tables.append(
                TableInfo(
                    table_name=table_name,
                    columns=columns
                )
            )
        
        return DatabaseSchema(
            database_name=database_name,
            tables=tables
        )
