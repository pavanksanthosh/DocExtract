"""Upload service proxy endpoints."""
import structlog
from fastapi import APIRouter, Depends, UploadFile, File
from fastapi.responses import JSONResponse
from typing import List

from app.config import settings
from app.middleware.auth import get_current_user, generate_request_id, User
from app.utils.http_client import http_client, ServiceError

logger = structlog.get_logger()

router = APIRouter(prefix="/api/upload/v1", tags=["upload"])


@router.post("/invoices")
async def upload_invoice(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user)
):
    """
    Proxy single invoice upload to upload service.
    Requires authentication.
    """
    request_id = generate_request_id()
    
    try:
        # Read file content
        file_content = await file.read()
        
        status_code, response = await http_client.call_service(
            method="POST",
            service_url=settings.UPLOAD_SERVICE_URL,
            path="/v1/invoices",
            user=current_user,
            request_id=request_id,
            files={"file": (file.filename, file_content, file.content_type)}
        )
        return JSONResponse(status_code=status_code, content=response)
    except ServiceError as e:
        logger.error("upload_invoice_failed", error=str(e), request_id=request_id, user_id=current_user.id)
        return JSONResponse(status_code=e.status_code, content=e.detail)


@router.post("/invoices/bulk")
async def upload_invoices_bulk(
    files: List[UploadFile] = File(...),
    current_user: User = Depends(get_current_user)
):
    """
    Proxy bulk invoice upload to upload service.
    Requires authentication.
    """
    request_id = generate_request_id()
    
    try:
        # Prepare files for upload
        files_data = []
        for file in files:
            file_content = await file.read()
            files_data.append(("files", (file.filename, file_content, file.content_type)))
        
        status_code, response = await http_client.call_service(
            method="POST",
            service_url=settings.UPLOAD_SERVICE_URL,
            path="/v1/invoices/bulk",
            user=current_user,
            request_id=request_id,
            files=files_data
        )
        return JSONResponse(status_code=status_code, content=response)
    except ServiceError as e:
        logger.error("bulk_upload_failed", error=str(e), request_id=request_id, user_id=current_user.id)
        return JSONResponse(status_code=e.status_code, content=e.detail)
