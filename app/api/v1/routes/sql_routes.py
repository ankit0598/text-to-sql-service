# filename: app/api/v1/routes/sql_routes.py

import logging
from fastapi import APIRouter, HTTPException

from app.models.request_models import SQLGenerationRequest
from app.models.response_models import SQLGenerationResponse, TimingSummary
from app.graph.sql_generation_graph import sql_generation_graph
from app.utils.sql_parser import SQLParser
from app.utils.sql_cleaner import (clean_sql_response, format_sql_response)
from app.services.database_registry import DatabaseRegistry

logger = logging.getLogger(__name__)

router = APIRouter()

# Instantiate singleton services
registry = DatabaseRegistry.get_instance()


@router.post("/generate-sql", response_model=SQLGenerationResponse)
async def generate_sql(request: SQLGenerationRequest):
    """
    Generate SQL from a natural language question.
    
    Args:
        request: SQLGenerationRequest with database and question
    
    Returns:
        SQLGenerationResponse with generated SQL and validation results
    
    Raises:
        HTTPException 404: Database not registered in DatabaseRegistry
        HTTPException 500: Internal error during SQL generation
    """
    try:
        # Validate that database is registered
        db_config = registry.get_database(request.database)
        if not db_config:
            logger.warning(f"[SQL Routes] Database '{request.database}' not registered")
            raise HTTPException(
                status_code=404,
                detail={
                    "error_code": "DATABASE_NOT_FOUND",
                    "message": f"Database '{request.database}' is not registered. Please use POST /api/v1/databases/connect first.",
                },
            )

        # Invoke graph with timing
        result = sql_generation_graph.invoke(
            {
                "database_name": request.database,
                "question": request.question
            }
        )

        raw_generated_sql = result.get("generated_sql", "")
        generated_sql = clean_sql_response(raw_generated_sql)
        formatted_sql = format_sql_response(generated_sql, dialect="tsql")

        # Use graph validation as authoritative source
        is_valid = result["validation_passed"]
        validation_message = result.get("validation_message", "")

        # Get separate validation flags
        syntax_valid = result.get("syntax_valid", SQLParser.is_valid_sql(generated_sql))
        schema_valid = result.get("schema_valid")
        
        # Get metadata populated by ValidationAgent
        sql_type = result.get("sql_type", "UNKNOWN")
        risk_level = result.get("risk_level", "UNKNOWN")
        tables_used = result.get("tables_used", [])
        columns_used = result.get("columns_used", [])
        retry_count = result.get("retry_count", 0)

        # Optional: Separate syntax validation for transparency
        syntax_valid = SQLParser.is_valid_sql(generated_sql)
        
        # Determine if repair was attempted
        repair_attempted = retry_count > 0

        # Extract timing information
        timings = result.get("timings", {})
        
        # Build timing summary
        timing_summary = TimingSummary(
            total_execution_time=timings.get("total_execution", 0.0),
            intent_detection_time=timings.get("intent_detection"),
            schema_retrieval_time=timings.get("schema_retrieval"),
            sql_generation_time=timings.get("sql_generation"),
            validation_time=timings.get("validation"),
            repair_time=sum(
                v for k, v in timings.items() 
                if k.startswith("repair_attempt_")
            ) if repair_attempted else None,
            llm_total_time=timings.get("llm_total")
        )

        return SQLGenerationResponse(
            success=is_valid,
            question=request.question,
            sql=generated_sql,
            formatted_sql=formatted_sql,
            sql_type=sql_type,
            risk_level=risk_level,
            tables_used=tables_used,
            columns_used=columns_used,
            dialect="tsql",
            is_valid=is_valid,
            syntax_valid=syntax_valid,
            validation_message=validation_message,
            repair_attempted=repair_attempted,
            retry_count=retry_count,
            timing=timing_summary,
            timing_breakdown=timings  # Optional: full breakdown
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[SQL Routes] Error generating SQL: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=str(e)
        )
