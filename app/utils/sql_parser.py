# filename: app/utils/sql_parser.py

from typing import List, Dict, Optional, Set
import sqlglot 
from sqlglot import expressions
from sqlglot.expressions import Table, Column, Alias


class SQLParser: 
    @staticmethod
    def parse_sql(sql: str):
        """
        Parse SQL into AST.
        Raises exception if SQL is invalid.
        """
        return sqlglot.parse_one(sql, dialect="tsql")
    
    @staticmethod 
    def is_valid_sql(sql: str) -> bool:
        """
        Checks whether SQL can be parsed.
        """
        try: 
            SQLParser.parse_sql(sql)
            return True
        except Exception:
            return False
    
    @staticmethod
    def extract_tables(sql: str) -> List[str]:
        """
        Extract table names from SQL.
        """
        parsed = SQLParser.parse_sql(sql)
        tables = [table.name
                  for table in parsed.find_all(expressions.Table)]
        return list(set(tables))
    
    @staticmethod
    def extract_columns(sql: str) -> List[str]:
        """
        Extract column names from SQL.
        """
        parsed = SQLParser.parse_sql(sql)
        columns = [column.name 
                   for column in parsed.find_all(expressions.Column)]
        return list(set(columns))
    
    @staticmethod
    def extract_table_aliases(sql: str) -> Dict[str, str]:
        """
        Extract table alias mappings from SQL.
        
        Returns:
            Dict mapping alias -> table_name
            Example: {'c': 'customers', 'o': 'orders'}
        
        Examples:
            >>> extract_table_aliases("SELECT * FROM customers c")
            {'c': 'customers'}
            
            >>> extract_table_aliases("FROM customers AS c JOIN orders AS o ON c.id = o.cust_id")
            {'c': 'customers', 'o': 'orders'}
        """
        parsed = SQLParser.parse_sql(sql)
        alias_map = {}
        
        # Find all Table expressions
        for table_expr in parsed.find_all(Table):
            table_name = table_expr.name
            
            # Method 1: Check if table has an alias via parent Alias node
            parent = table_expr.parent
            
            if isinstance(parent, Alias):
                alias_name = parent.alias
                alias_map[alias_name] = table_name
            else:
                # Method 2: Check table_expr.alias directly (handles "AS" keyword)
                if hasattr(table_expr, 'alias') and table_expr.alias:
                    alias_name = table_expr.alias
                    alias_map[alias_name] = table_name
                else:
                    # No alias, table references itself
                    alias_map[table_name] = table_name
        
        return alias_map
    
    @staticmethod
    def extract_qualified_columns(sql: str) -> List[Dict[str, str]]:
        """
        Extract qualified column references (table.column or alias.column).
        
        Returns:
            List of dicts with 'qualifier' and 'column' keys
            Example: [{'qualifier': 'c', 'column': 'customer_id'}]
        
        Examples:
            >>> extract_qualified_columns("SELECT c.name, o.total FROM customers c")
            [{'qualifier': 'c', 'column': 'name'}, {'qualifier': 'o', 'column': 'total'}]
        """
        parsed = SQLParser.parse_sql(sql)
        qualified_columns = []
        
        for col in parsed.find_all(Column):
            # Check if column has a table qualifier
            if col.table:
                qualified_columns.append({
                    'qualifier': col.table,
                    'column': col.name
                })
        
        return qualified_columns
    
    @staticmethod
    def extract_unqualified_columns(sql: str) -> List[str]:
        """
        Extract unqualified column references (columns without table prefix).
        
        Returns:
            List of column names without qualifiers
        
        Examples:
            >>> extract_unqualified_columns("SELECT name, total FROM customers")
            ['name', 'total']
        """
        parsed = SQLParser.parse_sql(sql)
        unqualified_columns = []
        
        for col in parsed.find_all(Column):
            # Only include columns without table qualifier
            if not col.table:
                unqualified_columns.append(col.name)
        
        return list(set(unqualified_columns))
    
    @staticmethod
    def extract_output_aliases(sql: str) -> Set[str]:
        """
        Extract output column aliases (AS aliases in SELECT clause).
        
        Returns:
            Set of output alias names
        
        Examples:
            >>> extract_output_aliases("SELECT SUM(amount) AS total_revenue")
            {'total_revenue'}
            
            >>> extract_output_aliases("SELECT name, COUNT(*) AS cnt")
            {'cnt'}
        """
        parsed = SQLParser.parse_sql(sql)
        output_aliases = set()
        
        # Find all Alias nodes in the SELECT clause
        for alias_node in parsed.find_all(Alias):
            # Check if this is a SELECT clause alias (not a table alias)
            # Table aliases are children of Table nodes
            if not isinstance(alias_node.this, Table):
                output_aliases.add(alias_node.alias)
        
        return output_aliases
    
    @staticmethod
    def get_referenced_tables(sql: str) -> Set[str]:
        """
        Get all tables referenced in the query (including in JOINs).
        
        Returns:
            Set of table names
        """
        parsed = SQLParser.parse_sql(sql)
        tables = set()
        
        for table_expr in parsed.find_all(Table):
            tables.add(table_expr.name)
        
        return tables
    
    @staticmethod
    def extract_join_conditions(sql: str) -> List[Dict[str, any]]:
        """
        Extract JOIN conditions with their qualified columns.
        
        Returns:
            List of join conditions with left/right qualifiers and columns
        
        Example:
            >>> extract_join_conditions("JOIN orders o ON c.id = o.customer_id")
            [{
                'left_qualifier': 'c',
                'left_column': 'id',
                'right_qualifier': 'o',
                'right_column': 'customer_id',
                'condition': 'c.id = o.customer_id'
            }]
        """
        parsed = SQLParser.parse_sql(sql)
        join_conditions = []
        
        # Find all JOIN nodes
        for join in parsed.find_all(expressions.Join):
            # CRITICAL FIX: Safely get ON condition
            try:
                # Get the ON condition from args dict (safer than direct attribute)
                on_condition = join.args.get("on")
                
                if on_condition:
                    # Get SQL representation of condition
                    condition_str = on_condition.sql(dialect="tsql")
                    
                    # Find all columns in the condition
                    columns_in_condition = []
                    for col in on_condition.find_all(Column):
                        columns_in_condition.append({
                            'qualifier': col.table if col.table else None,
                            'column': col.name
                        })
                    
                    if len(columns_in_condition) >= 2:
                        join_conditions.append({
                            'left_qualifier': columns_in_condition[0]['qualifier'],
                            'left_column': columns_in_condition[0]['column'],
                            'right_qualifier': columns_in_condition[1]['qualifier'],
                            'right_column': columns_in_condition[1]['column'],
                            'condition': condition_str
                        })
            except Exception as e:
                # Skip this JOIN if we can't parse it safely
                # This prevents the validation from crashing
                print(f"⚠️  Warning: Could not parse JOIN condition: {e}")
                continue
        
        return join_conditions
