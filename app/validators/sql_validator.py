# filename: app/validators/sql_validator.py

import sqlglot
from typing import Dict, Set, List
from app.database.schema_repository import SchemaRepository
from app.utils.sql_parser import SQLParser
from app.models.validation_result import ValidationResult


class SQLValidator:
    """
    Validates generated SQL for Microsoft SQL Server.
    Implements alias-aware schema validation with CTE support.
    """
    
    # ============================================================
    # NEW: System catalog schemas and tables (SQL Server 2016+)
    # ============================================================
    SYSTEM_SCHEMAS = {
        'information_schema',  # ANSI standard information schema
        'sys',                 # SQL Server system catalog
        'sysadmin',           # System administration views
        'msdb',               # SQL Server Agent database
    }
    
    SYSTEM_TABLES = {
        # INFORMATION_SCHEMA views (ANSI standard)
        'tables', 'columns', 'views', 'table_constraints',
        'referential_constraints', 'key_column_usage',
        'constraint_column_usage', 'table_privileges',
        'column_privileges', 'schemata', 'domains',
        'domain_constraints', 'check_constraints',
        'routines', 'parameters', 'routine_columns',
        
        # sys catalog views (SQL Server)
        'objects', 'databases', 'schemas', 'indexes',
        'foreign_keys', 'foreign_key_columns',
        'identity_columns', 'computed_columns',
        'default_constraints', 'check_constraints',
        'triggers', 'procedures', 'sql_modules',
        'types', 'partitions', 'allocation_units',
        'dm_exec_requests', 'dm_exec_sessions',
        'server_principals', 'database_principals',
    }
    # ============================================================
    # END NEW SECTION
    # ============================================================
    
    def __init__(self):
        self.schema_repo = SchemaRepository()
    
    # ============================================================
    # NEW: System table detection method
    # ============================================================
    def _is_system_table(self, table_name: str) -> bool:
        """
        Check if a table reference is a system catalog table.
        
        System tables include:
        - INFORMATION_SCHEMA.* (ANSI standard)
        - sys.* (SQL Server system catalog)
        - Known system tables by name
        
        Args:
            table_name: Table name (may be qualified like 'sys.tables')
        
        Returns:
            True if this is a system table that should skip validation
        """
        table_lower = table_name.lower()
        
        # Check if it's schema-qualified (schema.table)
        if '.' in table_lower:
            parts = table_lower.split('.')
            if len(parts) == 2:
                schema, table = parts
                # Check if schema is a system schema
                if schema in self.SYSTEM_SCHEMAS:
                    return True
        
        # Check if unqualified table name is a known system table
        # (e.g., "tables" without schema qualifier)
        table_base = table_lower.split('.')[-1]  # Get last part
        if table_base in self.SYSTEM_TABLES:
            return True
        
        return False
    # ============================================================
    # END NEW SECTION
    # ============================================================
    
    def validate(
        self,
        database_name: str,
        sql: str
    ) -> ValidationResult:
        """
        Validate SQL syntax and schema compliance with alias-aware validation.
        
        Args:
            database_name: Target database name
            sql: Generated SQL statement
        
        Returns:
            ValidationResult with is_valid flag and detailed message
        """
        try:
            # Step 1: Parse SQL (syntax validation)
            try:
                parsed = sqlglot.parse_one(sql, read="tsql")
            except sqlglot.errors.ParseError as ex:
                return ValidationResult(
                    is_valid=False,
                    message=f"T-SQL Syntax Error: {str(ex)}"
                )
            
            # Step 2: Extract CTEs FIRST (critical for validation)
            cte_names = self._extract_cte_names(sql)
            
            # Step 3: Get schema
            schema = self.schema_repo.get_schema(database_name)
            
            # Step 4: Build schema lookup structures
            schema_tables = self._build_schema_lookup(schema)
            
            # Step 5: Extract SQL components
            alias_map = SQLParser.extract_table_aliases(sql)
            qualified_columns = SQLParser.extract_qualified_columns(sql)
            unqualified_columns = SQLParser.extract_unqualified_columns(sql)
            output_aliases = SQLParser.extract_output_aliases(sql)
            referenced_tables = SQLParser.get_referenced_tables(sql)
            
            print("\n" + "=" * 60)
            print("ALIAS-AWARE VALIDATION (WITH CTE SUPPORT)")
            print(f"CTEs Detected: {cte_names}")
            print(f"Alias Map: {alias_map}")
            print(f"Qualified Columns: {qualified_columns}")
            print(f"Unqualified Columns: {unqualified_columns}")
            print(f"Output Aliases: {output_aliases}")
            print(f"Referenced Tables: {referenced_tables}")
            print("=" * 60)
            
            # Step 6: Validate tables exist (EXCLUDING CTEs)
            table_validation = self._validate_tables(
                referenced_tables,
                schema_tables,
                cte_names
            )
            if not table_validation.is_valid:
                return table_validation
            
            # Step 7: Validate alias mappings (EXCLUDING CTEs)
            alias_validation = self._validate_aliases(
                alias_map,
                schema_tables,
                cte_names
            )
            if not alias_validation.is_valid:
                return alias_validation
            
            # Step 8: Validate qualified columns (EXCLUDING CTEs)
            qualified_validation = self._validate_qualified_columns(
                qualified_columns,
                alias_map,
                schema_tables,
                output_aliases,
                cte_names
            )
            if not qualified_validation.is_valid:
                return qualified_validation
            
            # Step 9: Validate unqualified columns
            unqualified_validation = self._validate_unqualified_columns(
                unqualified_columns,
                alias_map,
                schema_tables,
                output_aliases
            )
            if not unqualified_validation.is_valid:
                return unqualified_validation
            
            # Step 10: Validate JOIN conditions specifically (EXCLUDING CTEs)
            join_validation = self._validate_join_conditions(
                sql,
                alias_map,
                schema_tables,
                cte_names
            )
            if not join_validation.is_valid:
                return join_validation
            
            return ValidationResult(
                is_valid=True,
                message="SQL validation successful. All columns validated against correct tables."
            )
        
        except Exception as ex:
            return ValidationResult(
                is_valid=False,
                message=f"Validation Error: {str(ex)}"
            )
    
    def _extract_cte_names(self, sql: str) -> Set[str]:
        """
        Extract CTE (Common Table Expression) names from SQL.
        
        CTEs are defined in WITH clauses like:
        WITH cte_name AS (SELECT ...), another_cte AS (SELECT ...)
        
        Args:
            sql: SQL statement
        
        Returns:
            Set of CTE names (lowercase)
        """
        cte_names = set()
        
        try:
            parsed = sqlglot.parse_one(sql, read="tsql")
            
            # Walk the AST to find CTE nodes
            for cte in parsed.find_all(sqlglot.exp.CTE):
                if cte.alias:
                    cte_names.add(cte.alias.lower())
        
        except Exception:
            # If parsing fails, fall back to simple regex
            import re
            # Match: WITH cte_name AS ( or , cte_name AS (
            pattern = r'(?:WITH|,)\s+([a-zA-Z_][a-zA-Z0-9_]*)\s+AS\s*\('
            matches = re.findall(pattern, sql, re.IGNORECASE)
            cte_names = {name.lower() for name in matches}
        
        return cte_names
    
    def _build_schema_lookup(self, schema) -> Dict[str, Set[str]]:
        """
        Build a lookup dict of {table_name: {column_names}}.
        
        Args:
            schema: Schema object from repository
        
        Returns:
            Dict mapping table_name (lowercase) to set of column_names (lowercase)
        """
        schema_tables = {}
        
        for table in schema.tables:
            table_name_lower = table.table_name.lower()
            schema_tables[table_name_lower] = {
                col.column_name.lower()
                for col in table.columns
            }
        
        return schema_tables
    
    def _validate_tables(
        self,
        referenced_tables: Set[str],
        schema_tables: Dict[str, Set[str]],
        cte_names: Set[str]
    ) -> ValidationResult:
        """
        Validate that all referenced tables exist in schema OR are CTEs OR are system tables.
        
        Args:
            referenced_tables: Set of table names from SQL
            schema_tables: Schema lookup dict
            cte_names: Set of CTE names to exclude from validation
        """
        for table in referenced_tables:
            table_lower = table.lower()
            
            # Skip if this is a CTE
            if table_lower in cte_names:
                continue
            
            # ============================================================
            # NEW: Skip if this is a system catalog table
            # ============================================================
            if self._is_system_table(table):
                continue
            # ============================================================
            # END NEW SECTION
            # ============================================================
            
            # Validate physical table exists
            if table_lower not in schema_tables:
                return ValidationResult(
                    is_valid=False,
                    message=f"Table '{table}' does not exist in database schema."
                )
        
        return ValidationResult(is_valid=True, message="")
    
    def _validate_aliases(
        self,
        alias_map: Dict[str, str],
        schema_tables: Dict[str, Set[str]],
        cte_names: Set[str]
    ) -> ValidationResult:
        """
        Validate that all aliased tables exist in schema OR are CTEs OR are system tables.
        
        Args:
            alias_map: Dict mapping alias -> table_name
            schema_tables: Schema lookup dict
            cte_names: Set of CTE names to exclude from validation
        """
        for alias, table_name in alias_map.items():
            table_lower = table_name.lower()
            
            # Skip if this is a CTE
            if table_lower in cte_names:
                continue
            
            # ============================================================
            # NEW: Skip if this is a system catalog table
            # ============================================================
            if self._is_system_table(table_name):
                continue
            # ============================================================
            # END NEW SECTION
            # ============================================================
            
            # Validate physical table exists
            if table_lower not in schema_tables:
                return ValidationResult(
                    is_valid=False,
                    message=f"Table '{table_name}' (alias '{alias}') does not exist in database schema."
                )
        
        return ValidationResult(is_valid=True, message="")
    
    def _validate_qualified_columns(
        self,
        qualified_columns: List[Dict[str, str]],
        alias_map: Dict[str, str],
        schema_tables: Dict[str, Set[str]],
        output_aliases: Set[str],
        cte_names: Set[str]
    ) -> ValidationResult:
        """
        Validate qualified columns (table.column or alias.column).
        
        EXCLUDES CTEs from validation since we can't know their internal structure.
        """
        for qual_col in qualified_columns:
            qualifier = qual_col['qualifier']
            column = qual_col['column']
            
            # Skip if this is an output alias being referenced
            if column.lower() in {a.lower() for a in output_aliases}:
                continue
            
            # Resolve qualifier to actual table name
            qualifier_lower = qualifier.lower()
            
            if qualifier_lower in alias_map:
                # Qualifier is an alias
                table_name = alias_map[qualifier_lower]
            else:
                # Qualifier might be the table name itself
                table_name = qualifier
            
            table_name_lower = table_name.lower()
            column_lower = column.lower()
            
            # Skip if this references a CTE (we can't validate CTE columns)
            if table_name_lower in cte_names:
                continue
            
            # ============================================================
            # NEW: Skip if this references a system table (we can't validate system table columns)
            # ============================================================
            if self._is_system_table(table_name):
                continue
            # ============================================================
            # END NEW SECTION
            # ============================================================
            
            # Check if table exists
            if table_name_lower not in schema_tables:
                return ValidationResult(
                    is_valid=False,
                    message=f"Table '{table_name}' for qualifier '{qualifier}' does not exist in schema."
                )
            
            # Check if column exists on the specific table
            if column_lower not in schema_tables[table_name_lower]:
                return ValidationResult(
                    is_valid=False,
                    message=(
                        f"Column '{column}' does not exist on table '{table_name}' "
                        f"for alias/qualifier '{qualifier}'. "
                        f"Available columns: {', '.join(sorted(schema_tables[table_name_lower]))}"
                    )
                )
        
        return ValidationResult(is_valid=True, message="")
    
    def _validate_unqualified_columns(
        self,
        unqualified_columns: List[str],
        alias_map: Dict[str, str],
        schema_tables: Dict[str, Set[str]],
        output_aliases: Set[str]
    ) -> ValidationResult:
        """
        Validate unqualified columns.
        
        Unqualified columns must:
        1. Exist in at least one referenced table, AND
        2. Be unambiguous (not exist in multiple tables unless same column)
        
        NOTE: We can't fully validate unqualified columns when CTEs are present,
        since CTEs might introduce columns we don't know about. We'll be lenient here.
        """
        # Get all referenced tables
        referenced_tables = set(alias_map.values())
        
        for column in unqualified_columns:
            column_lower = column.lower()
            
            # Skip if this is an output alias
            if column_lower in {a.lower() for a in output_aliases}:
                continue
            
            # Skip common SQL keywords/functions that might be parsed as columns
            if column_lower in {'*'}:
                continue
            
            # Find which tables contain this column
            tables_with_column = []
            for table_name in referenced_tables:
                table_lower = table_name.lower()
                if table_lower in schema_tables:
                    if column_lower in schema_tables[table_lower]:
                        tables_with_column.append(table_name)
            
            # If column exists in at least one known table, it's valid
            # (We're lenient because CTEs might introduce unknown columns)
            if tables_with_column:
                # Warn if ambiguous (exists in multiple tables)
                if len(tables_with_column) > 1:
                    return ValidationResult(
                        is_valid=False,
                        message=(
                            f"Unqualified column '{column}' is ambiguous. "
                            f"It exists in multiple tables: {', '.join(tables_with_column)}. "
                            f"Please qualify the column with a table alias."
                        )
                    )
            # If no known tables have this column, it might be from a CTE
            # We'll allow it (be lenient with CTEs)
        
        return ValidationResult(is_valid=True, message="")
    
    def _validate_join_conditions(
        self,
        sql: str,
        alias_map: Dict[str, str],
        schema_tables: Dict[str, Set[str]],
        cte_names: Set[str]
    ) -> ValidationResult:
        """
        Specifically validate JOIN conditions.
        
        This provides targeted error messages for JOIN problems.
        EXCLUDES CTEs from validation.
        """
        join_conditions = SQLParser.extract_join_conditions(sql)
        
        for join_cond in join_conditions:
            left_qual = join_cond.get('left_qualifier')
            left_col = join_cond.get('left_column')
            right_qual = join_cond.get('right_qualifier')
            right_col = join_cond.get('right_column')
            condition = join_cond.get('condition')
            
            # Validate left side
            if left_qual:
                left_table = alias_map.get(left_qual.lower(), left_qual)
                left_table_lower = left_table.lower()
                
                # Skip if this is a CTE
                if left_table_lower in cte_names:
                    continue
                
                # ============================================================
                # NEW: Skip if this is a system table
                # ============================================================
                if self._is_system_table(left_table):
                    continue
                # ============================================================
                # END NEW SECTION
                # ============================================================
                
                if left_table_lower not in schema_tables:
                    return ValidationResult(
                        is_valid=False,
                        message=f"In JOIN condition '{condition}': Table '{left_table}' does not exist."
                    )
                
                if left_col.lower() not in schema_tables[left_table_lower]:
                    return ValidationResult(
                        is_valid=False,
                        message=(
                            f"In JOIN condition '{condition}': "
                            f"Column '{left_col}' does not exist on table '{left_table}' (alias '{left_qual}'). "
                            f"Available columns: {', '.join(sorted(schema_tables[left_table_lower]))}"
                        )
                    )
            
            # Validate right side
            if right_qual:
                right_table = alias_map.get(right_qual.lower(), right_qual)
                right_table_lower = right_table.lower()
                
                # Skip if this is a CTE
                if right_table_lower in cte_names:
                    continue
                
                # ============================================================
                # NEW: Skip if this is a system table
                # ============================================================
                if self._is_system_table(right_table):
                    continue
                # ============================================================
                # END NEW SECTION
                # ============================================================
                
                if right_table_lower not in schema_tables:
                    return ValidationResult(
                        is_valid=False,
                        message=f"In JOIN condition '{condition}': Table '{right_table}' does not exist."
                    )
                
                if right_col.lower() not in schema_tables[right_table_lower]:
                    return ValidationResult(
                        is_valid=False,
                        message=(
                            f"In JOIN condition '{condition}': "
                            f"Column '{right_col}' does not exist on table '{right_table}' (alias '{right_qual}'). "
                            f"Available columns: {', '.join(sorted(schema_tables[right_table_lower]))}"
                        )
                    )
        
        return ValidationResult(is_valid=True, message="")
