"""Main FastAPI application for upload service."""
import structlog
from fastapi import FastAPI, Request, Depends, HTTPException, status, UploadFile, File
from sqlalchemy.orm import Session
from typing import List

from app.config import settings
from app.middleware.internal_auth import verify_internal_token
from app.repositories import JobRepository, BatchRepository
from app.schemas import UploadResponse, BulkUploadResponse
from app.utils.s3_client import s3_client
from app.utils.redis_client import redis_client
from app.utils.file_validator import validate_file, validate_file_size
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
    title="DocExtract Upload Service",
    description="File upload and job creation service",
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
    # TODO: Check MinIO and Redis connectivity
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


@app.post("/v1/invoices", response_model=dict)
async def upload_invoice(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    """
    Upload single invoice file.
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
    request_id = request.state.request_id
    
    # Validate file type
    validate_file(file)
    
    # Read file content
    file_content = await file.read()
    
    # Validate file size
    validate_file_size(file_content, file.filename)
    
    # Generate job ID
    job_id = JobRepository.generate_job_id()
    
    # Generate S3 key: {user_id}/{job_id}/{filename}
    s3_key = f"{user_id}/{job_id}/{file.filename}"
    
    try:
        # Upload to S3
        s3_client.upload_file(file_content, s3_key, file.content_type)
        
        # Create job record
        job = JobRepository.create_job(
            db=db,
            job_id=job_id,
            user_id=user_id,
            filename=file.filename,
            s3_key=s3_key
        )
        
        # Push to Redis queue
        redis_client.push_job_to_queue({
            "job_id": job_id,
            "user_id": str(user_id),
            "s3_key": s3_key,
            "filename": file.filename
        })
        
        logger.info(
            "invoice_uploaded",
            job_id=job_id,
            user_id=user_id,
            filename=file.filename,
            request_id=request_id
        )
        
        return {
            "data": {
                "job_id": job_id,
                "filename": file.filename,
                "status": "pending"
            }
        }
        
    except Exception as e:
        logger.error(
            "upload_failed",
            job_id=job_id,
            user_id=user_id,
            error=str(e),
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": {"code": "UPLOAD_FAILED", "message": str(e)}}
        )


@app.post("/v1/invoices/bulk", response_model=dict)
async def upload_invoices_bulk(
    request: Request,
    files: List[UploadFile] = File(...),
    db: Session = Depends(get_db)
):
    """
    Upload multiple invoice files.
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
    request_id = request.state.request_id
    
    # Generate batch ID
    batch_id_str = BatchRepository.generate_batch_id()
    
    try:
        # Create batch record
        batch = BatchRepository.create_batch(
            db=db,
            batch_id=batch_id_str,
            user_id=user_id,
            total_files=len(files)
        )
        
        jobs = []
        
        # Process each file
        for file in files:
            # Validate file type
            validate_file(file)
            
            # Read file content
            file_content = await file.read()
            
            # Validate file size
            validate_file_size(file_content, file.filename)
            
            # Generate job ID
            job_id = JobRepository.generate_job_id()
            
            # Generate S3 key
            s3_key = f"{user_id}/{job_id}/{file.filename}"
            
            # Upload to S3
            s3_client.upload_file(file_content, s3_key, file.content_type)
            
            # Create job record
            job = JobRepository.create_job(
                db=db,
                job_id=job_id,
                user_id=user_id,
                filename=file.filename,
                s3_key=s3_key,
                batch_id=batch.id
            )
            
            # Push to Redis queue
            redis_client.push_job_to_queue({
                "job_id": job_id,
                "user_id": str(user_id),
                "s3_key": s3_key,
                "filename": file.filename
            })
            
            jobs.append({
                "job_id": job_id,
                "filename": file.filename,
                "status": "pending"
            })
        
        logger.info(
            "bulk_upload_completed",
            batch_id=batch_id_str,
            user_id=user_id,
            total_files=len(files),
            request_id=request_id
        )
        
        return {
            "data": {
                "batch_id": batch_id_str,
                "total_files": len(files),
                "jobs": jobs
            }
        }
        
    except Exception as e:
        logger.error(
            "bulk_upload_failed",
            batch_id=batch_id_str,
            user_id=user_id,
            error=str(e),
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": {"code": "BULK_UPLOAD_FAILED", "message": str(e)}}
        )

