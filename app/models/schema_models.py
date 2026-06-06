# filename: app/models/schema_models.py

from pydantic import BaseModel


class ColumnInfo(BaseModel):
    column_name: str
    data_type: str
    foreign_key_ref: str | None = None


class TableInfo(BaseModel):
    table_name: str
    columns: list[ColumnInfo]


class DatabaseSchema(BaseModel):
    database_name: str
    tables: list[TableInfo]
