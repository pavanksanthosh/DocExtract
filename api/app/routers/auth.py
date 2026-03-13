"""Auth service proxy endpoints."""
import structlog
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr

from app.config import settings
from app.middleware.auth import get_current_user, generate_request_id, User
from app.utils.http_client import http_client, ServiceError

logger = structlog.get_logger()

router = APIRouter(prefix="/api/auth/v1/auth", tags=["authentication"])


# Request/Response models
class SignupRequest(BaseModel):
    email: EmailStr
    password: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class PATRequest(BaseModel):
    name: str
    expires_in_days: int = 90


@router.post("/signup")
async def signup(request: SignupRequest):
    """
    Proxy signup request to auth service.
    No authentication required.
    """
    request_id = generate_request_id()
    
    try:
        status_code, response = await http_client.call_service(
            method="POST",
            service_url=settings.AUTH_SERVICE_URL,
            path="/v1/auth/signup",
            user=None,
            request_id=request_id,
            json=request.dict()
        )
        return JSONResponse(status_code=status_code, content=response)
    except ServiceError as e:
        logger.error("signup_failed", error=str(e), request_id=request_id)
        return JSONResponse(status_code=e.status_code, content=e.detail)


@router.post("/login")
async def login(request: LoginRequest):
    """
    Proxy login request to auth service.
    No authentication required.
    """
    request_id = generate_request_id()
    
    try:
        status_code, response = await http_client.call_service(
            method="POST",
            service_url=settings.AUTH_SERVICE_URL,
            path="/v1/auth/login",
            user=None,
            request_id=request_id,
            json=request.dict()
        )
        return JSONResponse(status_code=status_code, content=response)
    except ServiceError as e:
        logger.error("login_failed", error=str(e), request_id=request_id)
        return JSONResponse(status_code=e.status_code, content=e.detail)


@router.post("/refresh")
async def refresh(request: RefreshRequest):
    """
    Proxy refresh token request to auth service.
    No authentication required.
    """
    request_id = generate_request_id()
    
    try:
        status_code, response = await http_client.call_service(
            method="POST",
            service_url=settings.AUTH_SERVICE_URL,
            path="/v1/auth/refresh",
            user=None,
            request_id=request_id,
            json=request.dict()
        )
        return JSONResponse(status_code=status_code, content=response)
    except ServiceError as e:
        logger.error("refresh_failed", error=str(e), request_id=request_id)
        return JSONResponse(status_code=e.status_code, content=e.detail)


@router.post("/pat")
async def create_pat(
    request: PATRequest,
    current_user: User = Depends(get_current_user)
):
    """
    Proxy PAT creation request to auth service.
    Requires authentication.
    """
    request_id = generate_request_id()
    
    try:
        status_code, response = await http_client.call_service(
            method="POST",
            service_url=settings.AUTH_SERVICE_URL,
            path="/v1/auth/pat",
            user=current_user,
            request_id=request_id,
            json=request.dict()
        )
        return JSONResponse(status_code=status_code, content=response)
    except ServiceError as e:
        logger.error("create_pat_failed", error=str(e), request_id=request_id, user_id=current_user.id)
        return JSONResponse(status_code=e.status_code, content=e.detail)


@router.get("/pat")
async def list_pats(current_user: User = Depends(get_current_user)):
    """
    Proxy PAT list request to auth service.
    Requires authentication.
    """
    request_id = generate_request_id()
    
    try:
        status_code, response = await http_client.call_service(
            method="GET",
            service_url=settings.AUTH_SERVICE_URL,
            path="/v1/auth/pat",
            user=current_user,
            request_id=request_id
        )
        return JSONResponse(status_code=status_code, content=response)
    except ServiceError as e:
        logger.error("list_pats_failed", error=str(e), request_id=request_id, user_id=current_user.id)
        return JSONResponse(status_code=e.status_code, content=e.detail)


@router.delete("/pat/{token_id}")
async def revoke_pat(
    token_id: int,
    current_user: User = Depends(get_current_user)
):
    """
    Proxy PAT revocation request to auth service.
    Requires authentication.
    """
    request_id = generate_request_id()
    
    try:
        status_code, response = await http_client.call_service(
            method="DELETE",
            service_url=settings.AUTH_SERVICE_URL,
            path=f"/v1/auth/pat/{token_id}",
            user=current_user,
            request_id=request_id
        )
        return JSONResponse(status_code=status_code, content=response)
    except ServiceError as e:
        logger.error("revoke_pat_failed", error=str(e), request_id=request_id, user_id=current_user.id)
        return JSONResponse(status_code=e.status_code, content=e.detail)


@router.get("/me")
async def get_current_user_info(current_user: User = Depends(get_current_user)):
    """
    Proxy get current user request to auth service.
    Requires authentication.
    """
    request_id = generate_request_id()
    
    try:
        status_code, response = await http_client.call_service(
            method="GET",
            service_url=settings.AUTH_SERVICE_URL,
            path="/v1/auth/me",
            user=current_user,
            request_id=request_id
        )
        return JSONResponse(status_code=status_code, content=response)
    except ServiceError as e:
        logger.error("get_user_info_failed", error=str(e), request_id=request_id, user_id=current_user.id)
        return JSONResponse(status_code=e.status_code, content=e.detail)
