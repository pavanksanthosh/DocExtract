"""Dashboard aggregation endpoints."""
import structlog
from fastapi import APIRouter, Depends, HTTPException

from app.config import settings
from app.middleware.auth import get_current_user, generate_request_id, User
from app.utils.http_client import http_client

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
        recent_invoices = await http_client.call_service(
            method="GET",
            service_url=settings.JOB_SERVICE_URL,
            path="/v1/invoices",
            user=current_user,
            request_id=request_id,
            params={"page": 1, "limit": 10}
        )
        
        # TODO: Add more aggregations as needed
        # - Statistics from job service
        # - User info from auth service
        
        return {
            "data": {
                "recent_invoices": recent_invoices.get("data", []),
                "user": {
                    "id": current_user.id,
                    "email": current_user.email,
                    "role": current_user.role
                }
            }
        }
    except Exception as e:
        logger.error("dashboard_aggregation_failed", error=str(e), request_id=request_id, user_id=current_user.id)
        raise HTTPException(status_code=500, detail={"error": {"code": "DASHBOARD_FAILED", "message": str(e)}})
