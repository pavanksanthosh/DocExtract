"""Dashboard aggregation endpoints."""
import structlog
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.config import settings
from app.middleware.auth import get_current_user, generate_request_id, User
from app.utils.http_client import http_client, ServiceError

logger = structlog.get_logger()

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/dashboard")
async def get_dashboard(current_user: User = Depends(get_current_user)):
    """
    Aggregate dashboard data from multiple services.
    Requires authentication.
    
    Returns combined data:
    - Recent invoices
    - Processing statistics
    - User info
    """
    request_id = generate_request_id()
    
    try:
        # Call job service for recent invoices
        status_code, recent_invoices = await http_client.call_service(
            method="GET",
            service_url=settings.JOB_SERVICE_URL,
            path="/v1/invoices",
            user=current_user,
            request_id=request_id,
            params={"page": 1, "limit": 10}
        )
        
        # If job service returned an error, still return partial dashboard
        invoices_data = []
        if status_code == 200:
            data = recent_invoices.get("data", {})
            invoices_data = data.get("jobs", []) if isinstance(data, dict) else []
        
        return JSONResponse(
            status_code=200,
            content={
                "data": {
                    "recent_invoices": invoices_data,
                    "user": {
                        "id": current_user.id,
                        "email": current_user.email,
                        "role": current_user.role
                    }
                }
            }
        )
    except ServiceError as e:
        logger.error("dashboard_aggregation_failed", error=str(e), request_id=request_id, user_id=current_user.id)
        # Return partial dashboard with user info even if services fail
        return JSONResponse(
            status_code=200,
            content={
                "data": {
                    "recent_invoices": [],
                    "user": {
                        "id": current_user.id,
                        "email": current_user.email,
                        "role": current_user.role
                    },
                    "error": "Some data could not be loaded"
                }
            }
        )
