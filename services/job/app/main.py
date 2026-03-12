"""Main FastAPI application for job service."""
import structlog
from fastapi import FastAPI, Request, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import Optional

from app.config import settings
from app.middleware.internal_auth import verify_internal_token
from app.repositories import JobRepository, BatchRepository
from app.schemas import JobResponse, BatchResponse, JobListResponse, InvoiceResultResponse, LineItemResponse
from shared.database.connection import get_db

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
        response_data["result"] = {
            "invoice_number": job.result.invoice_number,
            "date": job.result.date,
            "vendor": job.result.vendor,
            "total": job.result.total,
            "currency": job.result.currency,
            "confidence": job.result.confidence,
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
        "data": jobs_data,
        "total": total,
        "page": page,
        "limit": limit
    }
