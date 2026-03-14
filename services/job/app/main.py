"""Main FastAPI application for job service."""
import structlog
from fastapi import FastAPI, Request, Depends, HTTPException, status, Query, UploadFile, File
from sqlalchemy.orm import Session
from typing import Optional

from app.config import settings
from app.middleware.internal_auth import verify_internal_token
from app.repositories import JobRepository, BatchRepository
from app.schemas import JobResponse, BatchResponse, JobListResponse, InvoiceResultResponse, LineItemResponse
from app.utils.s3_client import s3_client
from app.utils.redis_client import redis_client
from shared.database.connection import get_db
from shared.database.models import OCRDebugData, Job

# Configure structured logging
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.processors.JSONRenderer() if settings.LOG_FORMAT == "json" else structlog.dev.ConsoleRenderer(),
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger()

# Create FastAPI app (NO CORS - API server handles it)
app = FastAPI(
    title="DocExtract Job Service",
    description="Job status tracking and result retrieval service",
    version=settings.SERVICE_VERSION,
    docs_url="/docs",
)


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": settings.SERVICE_NAME}


@app.get("/ready")
async def readiness_check():
    """Readiness check endpoint."""
    return {"status": "ready", "service": settings.SERVICE_NAME}


@app.on_event("startup")
async def startup_event():
    """Run on application startup."""
    logger.info(
        "service_starting",
        service=settings.SERVICE_NAME,
        version=settings.SERVICE_VERSION,
    )


@app.on_event("shutdown")
async def shutdown_event():
    """Run on application shutdown."""
    logger.info(
        "service_stopping",
        service=settings.SERVICE_NAME,
    )


def _get_quality_data(db: Session, job: Job) -> dict | None:
    """
    Get quality data for a job from job columns or debug data.

    Args:
        db: Database session
        job: Job model instance

    Returns:
        Quality data dict or None if not available
    """
    # First try to get quality data from job columns (new schema)
    if job.quality_metrics is not None:
        quality_data = {
            "passed": job.quality_passed if job.quality_passed is not None else True,
            "metrics": job.quality_metrics or {},
            "issues": job.quality_issues or [],
            "short_circuited": job.short_circuited or False,
        }
        if job.status == "quality_failed" and job.error_message:
            quality_data["short_circuit_reason"] = job.error_message
        return quality_data

    # Fall back to debug data (legacy)
    debug_data = db.query(OCRDebugData).filter(OCRDebugData.job_id == job.id).first()

    if not debug_data:
        return None

    # Check if we have quality metrics
    metrics = debug_data.image_quality_metrics
    if not metrics:
        return None

    # Build quality response from debug data
    quality_data = {
        "passed": job.status != "quality_failed",
        "metrics": {},
        "issues": [],
        "short_circuited": job.status == "quality_failed",
    }

    # Extract metrics
    if isinstance(metrics, dict):
        quality_data["metrics"] = {
            "blur": metrics.get("blur_score", 0),
            "contrast": metrics.get("contrast_level", 0),
            "skew": metrics.get("skew_angle", 0),
            "glare": 1.0 if metrics.get("glare_detected", False) else 0.0,
            "perspective": metrics.get("perspective_distortion", 0),
        }

    # Add short-circuit reason if quality failed
    if job.status == "quality_failed" and job.error_message:
        quality_data["short_circuit_reason"] = job.error_message

    return quality_data


@app.get("/v1/invoices/{job_id}")
async def get_invoice_job(
    request: Request,
    job_id: str,
    db: Session = Depends(get_db)
):
    """
    Get job status and results.
    Requires authentication via internal token.
    """
    # Verify internal token and get user context
    await verify_internal_token(request)
    user_id = request.state.user_id

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"code": "MISSING_USER_CONTEXT", "message": "User context not found"}}
        )

    user_id = int(user_id)

    # Get job
    job = JobRepository.get_job_by_id(db, job_id, user_id)

    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "JOB_NOT_FOUND", "message": "Job not found"}}
        )

    # Build response
    response_data = {
        "job_id": job.job_id,
        "filename": job.filename,
        "status": job.status,
        "error_message": job.error_message,
        "created_at": job.created_at,
        "completed_at": job.completed_at
    }

    # Add result if available
    if job.result:
        # Get extra_fields from raw_json if available
        extra_fields = None
        if job.result.raw_json and isinstance(job.result.raw_json, dict):
            extra_fields = job.result.raw_json.get("extra_fields")

        response_data["result"] = {
            "invoice_number": job.result.invoice_number,
            "date": job.result.date,
            "vendor": job.result.vendor,
            "total": job.result.total,
            "currency": job.result.currency,
            "confidence": job.result.confidence,
            "validation_errors": job.result.validation_errors,
            "extra_fields": extra_fields,
            "line_items": [
                {
                    "description": item.description,
                    "quantity": item.quantity,
                    "unit_price": item.unit_price,
                    "total": item.total
                }
                for item in job.result.line_items
            ]
        }

    # Add quality data if available (from debug data or job columns)
    quality_data = _get_quality_data(db, job)
    if quality_data:
        response_data["quality"] = quality_data

    return {"data": response_data}


@app.get("/v1/batches/{batch_id}")
async def get_batch_status(
    request: Request,
    batch_id: str,
    db: Session = Depends(get_db)
):
    """
    Get batch status.
    Requires authentication via internal token.
    """
    # Verify internal token and get user context
    await verify_internal_token(request)
    user_id = request.state.user_id
    
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"code": "MISSING_USER_CONTEXT", "message": "User context not found"}}
        )
    
    user_id = int(user_id)
    
    # Get batch
    batch = BatchRepository.get_batch_by_id(db, batch_id, user_id)
    
    if not batch:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "BATCH_NOT_FOUND", "message": "Batch not found"}}
        )
    
    return {
        "data": {
            "batch_id": batch.batch_id,
            "total_files": batch.total_files,
            "completed": batch.completed,
            "failed": batch.failed,
            "status": batch.status,
            "created_at": batch.created_at
        }
    }


@app.get("/v1/batches/{batch_id}/results")
async def get_batch_results(
    request: Request,
    batch_id: str,
    db: Session = Depends(get_db)
):
    """
    Get all results for a batch.
    Requires authentication via internal token.
    """
    # Verify internal token and get user context
    await verify_internal_token(request)
    user_id = request.state.user_id
    
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"code": "MISSING_USER_CONTEXT", "message": "User context not found"}}
        )
    
    user_id = int(user_id)
    
    # Get batch
    batch = BatchRepository.get_batch_by_id(db, batch_id, user_id)
    
    if not batch:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "BATCH_NOT_FOUND", "message": "Batch not found"}}
        )
    
    # Get all jobs in batch
    jobs = BatchRepository.get_batch_jobs(db, batch.id, user_id)
    
    # Build response
    results = []
    for job in jobs:
        job_data = {
            "job_id": job.job_id,
            "filename": job.filename,
            "status": job.status,
            "error_message": job.error_message
        }
        
        if job.result:
            job_data["result"] = {
                "invoice_number": job.result.invoice_number,
                "date": job.result.date,
                "vendor": job.result.vendor,
                "total": job.result.total,
                "currency": job.result.currency,
                "confidence": job.result.confidence,
                "validation_errors": job.result.validation_errors,
                "line_items": [
                    {
                        "description": item.description,
                        "quantity": item.quantity,
                        "unit_price": item.unit_price,
                        "total": item.total
                    }
                    for item in job.result.line_items
                ]
            }
        
        results.append(job_data)
    
    return {"data": results}


@app.get("/v1/invoices")
async def list_invoices(
    request: Request,
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    status: Optional[str] = Query(None)
):
    """
    List user's invoices with pagination.
    Requires authentication via internal token.
    """
    # Verify internal token and get user context
    await verify_internal_token(request)
    user_id = request.state.user_id
    
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"code": "MISSING_USER_CONTEXT", "message": "User context not found"}}
        )
    
    user_id = int(user_id)
    
    # Get jobs
    jobs, total = JobRepository.list_user_jobs(db, user_id, page, limit, status)
    
    # Build response
    jobs_data = []
    for job in jobs:
        job_data = {
            "job_id": job.job_id,
            "filename": job.filename,
            "status": job.status,
            "created_at": job.created_at,
            "completed_at": job.completed_at
        }
        jobs_data.append(job_data)
    
    return {
        "data": {
            "jobs": jobs_data,
            "total": total,
            "page": page,
            "limit": limit
        }
    }


@app.get("/v1/invoices/{job_id}/debug")
async def get_job_debug_data(
    request: Request,
    job_id: str,
    stage: Optional[str] = Query(None, description="Filter by specific stage name"),
    db: Session = Depends(get_db)
):
    """
    Get OCR debug data for a job.
    Requires admin role.
    
    Args:
        job_id: The job UUID
        stage: Optional stage name to filter (raw_ocr_result, text_blocks, etc.)
    
    Returns:
        Full debug data or specific stage output
    """
    # Verify internal token and get user context
    await verify_internal_token(request)
    user_id = request.state.user_id
    user_role = request.state.user_role
    
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"code": "MISSING_USER_CONTEXT", "message": "User context not found"}}
        )
    
    # Require admin role
    if user_role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": {"code": "FORBIDDEN", "message": "Admin role required to access debug data"}}
        )
    
    # Find the job
    job = db.query(Job).filter(Job.job_id == job_id).first()
    
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "JOB_NOT_FOUND", "message": "Job not found"}}
        )
    
    # Get debug data
    debug_data = db.query(OCRDebugData).filter(OCRDebugData.job_id == job.id).first()
    
    if not debug_data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "DEBUG_DATA_NOT_FOUND", "message": "Debug data not found for this job"}}
        )
    
    # Build stages dictionary
    stages = {
        "raw_ocr_result": debug_data.raw_ocr_result,
        "text_blocks": debug_data.text_blocks,
        "layout_result": debug_data.layout_result,
        "anchor_results": debug_data.anchor_results,
        "table_results": debug_data.table_results,
        "preprocessing_metadata": debug_data.preprocessing_metadata,
        "image_quality_metrics": debug_data.image_quality_metrics,
        "structure_quality_score": debug_data.structure_quality_score,
        "validation_results": debug_data.validation_results,
        "structured_text": debug_data.structured_text,
        "llm_prompt": debug_data.llm_prompt,
        "llm_raw_response": debug_data.llm_raw_response,
        "llm_parsed_result": debug_data.llm_parsed_result,
        "llm_merged_result": debug_data.llm_merged_result
    }
    
    # Filter by stage if specified
    if stage:
        valid_stages = list(stages.keys())
        if stage not in valid_stages:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"error": {"code": "INVALID_STAGE", "message": f"Invalid stage. Valid stages: {', '.join(valid_stages)}"}}
            )
        return {"data": {stage: stages[stage]}}
    
    return {
        "data": {
            "job_id": job_id,
            "created_at": debug_data.created_at.isoformat() if debug_data.created_at else None,
            "stages": stages
        }
    }


@app.post("/v1/jobs/{job_id}/retry")
async def retry_job(
    request: Request,
    job_id: str,
    db: Session = Depends(get_db),
):
    """
    Retry a failed job with the same image, skipping quality checks.
    Useful when quality assessment short-circuited but user wants to process anyway.
    """
    await verify_internal_token(request)
    user_id = request.state.user_id

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"code": "MISSING_USER_CONTEXT", "message": "User context not found"}}
        )

    user_id = int(user_id)
    job = JobRepository.get_job_by_id(db, job_id, user_id)

    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "JOB_NOT_FOUND", "message": "Job not found"}}
        )

    # Reset job status
    job.status = "pending"
    job.error_message = None
    job.completed_at = None
    job.quality_passed = None
    job.quality_metrics = None
    job.quality_issues = None
    job.short_circuited = None

    # Clear existing results and debug data
    if job.result:
        db.delete(job.result)
    debug_data = db.query(OCRDebugData).filter(OCRDebugData.job_id == job.id).first()
    if debug_data:
        db.delete(debug_data)

    db.commit()

    # Re-queue with force_process flag to skip quality short-circuit
    redis_client.push_job_to_queue({
        "job_id": job_id,
        "user_id": str(user_id),
        "s3_key": job.s3_key,
        "filename": job.filename,
        "force_process": "true",
    })

    logger.info("job_retry_queued", job_id=job_id, user_id=user_id)

    return {"data": {"job_id": job_id, "status": "pending", "message": "Job requeued, skipping quality checks"}}


@app.post("/v1/jobs/{job_id}/reprocess")
async def reprocess_job(
    request: Request,
    job_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """
    Reprocess a job with a new image file.

    Deletes the old file from storage, uploads the new file,
    resets job status to pending, and requeues for processing.

    Requires authentication via internal token.
    """
    # Verify internal token and get user context
    await verify_internal_token(request)
    user_id = request.state.user_id
    request_id = getattr(request.state, "request_id", None)

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": {
                    "code": "MISSING_USER_CONTEXT",
                    "message": "User context not found",
                }
            },
        )

    user_id = int(user_id)

    # Get job
    job = JobRepository.get_job_by_id(db, job_id, user_id)

    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "JOB_NOT_FOUND", "message": "Job not found"}},
        )

    # Read new file content
    file_content = await file.read()

    # Store old S3 key for deletion
    old_s3_key = job.s3_key

    # Generate new S3 key
    new_s3_key = f"{user_id}/{job_id}/{file.filename}"

    try:
        # Delete old file from S3
        try:
            s3_client.delete_file(old_s3_key)
        except Exception as e:
            logger.warning(
                "old_file_deletion_failed",
                job_id=job_id,
                s3_key=old_s3_key,
                error=str(e),
            )

        # Upload new file to S3
        s3_client.upload_file(file_content, new_s3_key, file.content_type)

        # Update job record
        job.s3_key = new_s3_key
        job.filename = file.filename
        job.status = "pending"
        job.error_message = None
        job.completed_at = None

        # Clear any existing results
        if job.result:
            db.delete(job.result)

        # Clear debug data
        debug_data = (
            db.query(OCRDebugData).filter(OCRDebugData.job_id == job.id).first()
        )
        if debug_data:
            db.delete(debug_data)

        db.commit()

        # Push to Redis queue for reprocessing
        redis_client.push_job_to_queue(
            {
                "job_id": job_id,
                "user_id": str(user_id),
                "s3_key": new_s3_key,
                "filename": file.filename,
            }
        )

        logger.info(
            "job_reprocessed",
            job_id=job_id,
            user_id=user_id,
            old_s3_key=old_s3_key,
            new_s3_key=new_s3_key,
            request_id=request_id,
        )

        return {
            "data": {
                "job_id": job_id,
                "status": "pending",
                "message": "Job requeued with new image",
            }
        }

    except Exception as e:
        logger.error(
            "reprocess_failed",
            job_id=job_id,
            user_id=user_id,
            error=str(e),
            request_id=request_id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": {"code": "REPROCESS_FAILED", "message": str(e)}},
        )
