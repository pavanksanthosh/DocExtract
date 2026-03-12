"""Internal token verification middleware."""
import structlog
from fastapi import HTTPException, status, Request

from app.config import settings

logger = structlog.get_logger()


async def verify_internal_token(request: Request):
    """
    Verify internal token from API server.
    
    Args:
        request: HTTP request
        
    Raises:
        HTTPException: If internal token is invalid
    """
    # Skip verification for health checks
    if request.url.path in ["/health", "/ready"]:
        return
    
    internal_token = request.headers.get("X-Internal-Token")
    
    if not internal_token or internal_token != settings.INTERNAL_SERVICE_TOKEN:
        logger.warning("invalid_internal_token", path=request.url.path)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"code": "UNAUTHORIZED", "message": "Invalid internal token"}}
        )
    
    # Extract and store user context from headers
    user_id = request.headers.get("X-User-ID")
    user_role = request.headers.get("X-User-Role")
    request_id = request.headers.get("X-Request-ID")
    
    request.state.user_id = user_id
    request.state.user_role = user_role
    request.state.request_id = request_id


async def verify_admin_role(request: Request):
    """
    Verify user has admin role.
    
    Args:
        request: HTTP request
        
    Raises:
        HTTPException: If user is not admin
    """
    await verify_internal_token(request)
    
    user_role = request.state.user_role
    
    if user_role != "admin":
        logger.warning("insufficient_permissions", user_role=user_role)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": {"code": "INSUFFICIENT_PERMISSIONS", "message": "Admin access required"}}
        )
