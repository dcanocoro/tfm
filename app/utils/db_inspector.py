import inspect
from sqlalchemy.orm import DeclarativeMeta
from sqlalchemy import Column
from app.db.models import BalanceSheet, IncomeStatement, DailyPrice, CompanyOverview

def get_type_name(col_type):
    """Converts SQLAlchemy types to simple string representations."""
    type_str = str(col_type).lower()
    if 'varchar' in type_str or 'string' in type_str:
        return 'TEXT'
    if 'int' in type_str:
        return 'INTEGER'
    if 'numeric' in type_str or 'float' in type_str:
        return 'DECIMAL'
    if 'date' in type_str:
        return 'DATE'
    return 'TEXT' # Default

def get_schema_description() -> str:
    """
    Inspects the defined SQLAlchemy models and returns a text-based schema representation.
    """
    models = [BalanceSheet, IncomeStatement, DailyPrice, CompanyOverview]
    schema_lines = []

    for model in models:
        if not isinstance(model, DeclarativeMeta):
            continue
            
        table_name = model.__tablename__
        schema_lines.append(f"Table: {table_name}")
        schema_lines.append("Columns:")
        
        # Get columns
        mapper = inspect.get_annotations(model) # Inspect annotations for clarity if available, but SQLAlchemy models use attributes
        
        # Using SQLAlchemy inspection
        from sqlalchemy.inspection import inspect as sa_inspect
        mapper = sa_inspect(model)
        
        for column in mapper.columns:
            col_name = column.name
            col_type = get_type_name(column.type)
            schema_lines.append(f"  - {col_name} ({col_type})")
        
        schema_lines.append("") # Empty line between tables

    return "\n".join(schema_lines)
