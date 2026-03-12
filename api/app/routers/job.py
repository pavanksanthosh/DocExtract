"""Job service proxy endpoints."""
import structlog
from fastapi import APIRouter, Depends, HTTPException, Query

from app.config import settings
from app.middleware.auth import get_current_user, generate_request_id, User
from app.utils.http_client import http_client

logger = structlog.get_logger()

router = APIRouter(prefix="/api/job/v1", tags=["jobs"])


@router.get("/invoices/{job_id}")
async def get_invoice_job(
    job_id: str,
    current_user: User = Depends(get_current_user)
):
    """
    Proxy get invoice job status to job service.
    Requires authentication.
    """
    request_id = generate_request_id()
    
    try:
        response = await http_client.call_service(
            method="GET",
            service_url=settings.JOB_SERVICE_URL,
            path=f"/v1/invoices/{job_id}",
            user=current_user,
            request_id=request_id
        )
        return response
    except Exception as e:
        logger.error("get_job_failed", error=str(e), request_id=request_id, user_id=current_user.id, job_id=job_id)
        raise HTTPException(status_code=500, detail={"error": {"code": "GET_JOB_FAILED", "message": str(e)}})


@router.get("/batches/{batch_id}")
async def get_batch_status(
    batch_id: str,
    current_user: User = Depends(get_current_user)
):
    """
    Proxy get batch status to job service.
    Requires authentication.
    """
    request_id = generate_request_id()
    
    try:
        response = await http_client.call_service(
            method="GET",
            service_url=settings.JOB_SERVICE_URL,
            path=f"/v1/batches/{batch_id}",
            user=current_user,
            request_id=request_id
        )
        return response
    except Exception as e:
        logger.error("get_batch_failed", error=str(e), request_id=request_id, user_id=current_user.id, batch_id=batch_id)
        raise HTTPException(status_code=500, detail={"error": {"code": "GET_BATCH_FAILED", "message": str(e)}})


@router.get("/batches/{batch_id}/results")
async def get_batch_results(
    batch_id: str,
    current_user: User = Depends(get_current_user)
):
    """
    Proxy get batch results to job service.
    Requires authentication.
    """
    request_id = generate_request_id()
    
    try:
        response = await http_client.call_service(
            method="GET",
            service_url=settings.JOB_SERVICE_URL,
            path=f"/v1/batches/{batch_id}/results",
            user=current_user,
            request_id=request_id
        )
        return response
    except Exception as e:
        logger.error("get_batch_results_failed", error=str(e), request_id=request_id, user_id=current_user.id, batch_id=batch_id)
        raise HTTPException(status_code=500, detail={"error": {"code": "GET_BATCH_RESULTS_FAILED", "message": str(e)}})


@router.get("/invoices")
async def list_invoices(
    current_user: User = Depends(get_current_user),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    status: str = Query(None)
):
    """
    Proxy list invoices to job service.
    Requires authentication.
    """
    request_id = generate_request_id()
    
    try:
        params = {"page": page, "limit": limit}
        if status:
            params["status"] = status
        
        response = await http_client.call_service(
            method="GET",
            service_url=settings.JOB_SERVICE_URL,
            path="/v1/invoices",
            user=current_user,
            request_id=request_id,
            params=params
        )
        return response
    except Exception as e:
        logger.error("list_invoices_failed", error=str(e), request_id=request_id, user_id=current_user.id)
        raise HTTPException(status_code=500, detail={"error": {"code": "LIST_INVOICES_FAILED", "message": str(e)}})
