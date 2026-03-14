"""Main FastAPI application for auth service."""
import structlog
from fastapi import FastAPI, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
import secrets

from app.config import settings
from app.middleware.internal_auth import verify_internal_token
from app.schemas import (
    SignupRequest, LoginRequest, RefreshRequest, PATRequest,
    TokenResponse, PATResponse, UserResponse
)
from app.repositories import UserRepository, APITokenRepository
from app.utils.security import (
    hash_password, verify_password,
    create_access_token, create_refresh_token, decode_token
)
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

# Create FastAPI app
app = FastAPI(
    title="DocExtract Auth Service",
    description="Authentication and authorization service",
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


@app.post("/v1/auth/signup", response_model=dict)
async def signup(request: SignupRequest, db: Session = Depends(get_db)):
    """Create new user account."""
    # Check if user exists
    existing_user = UserRepository.get_user_by_email(db, request.email)
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": {"code": "USER_EXISTS", "message": "User already exists"}}
        )
    
    # Hash password
    password_hash = hash_password(request.password)
    
    # First user gets admin role
    role = "admin" if UserRepository.get_user_count(db) == 0 else "user"
    
    # Create user
    user = UserRepository.create_user(db, request.email, password_hash, role=role)
    
    logger.info("user_created", user_id=user.id, email=user.email, role=user.role)
    
    return {"data": {"user_id": user.id, "email": user.email, "role": user.role}}


@app.post("/v1/auth/login", response_model=TokenResponse)
async def login(request: LoginRequest, db: Session = Depends(get_db)):
    """Authenticate user and return tokens."""
    # Get user
    user = UserRepository.get_user_by_email(db, request.email)
    if not user or not verify_password(request.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"code": "INVALID_CREDENTIALS", "message": "Invalid email or password"}}
        )
    
    # Create tokens
    access_token = create_access_token(user.id, user.email, user.role)
    refresh_token = create_refresh_token(user.id)
    
    logger.info("user_logged_in", user_id=user.id, email=user.email)
    
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token
    )


@app.post("/v1/auth/refresh", response_model=TokenResponse)
async def refresh(request: RefreshRequest, db: Session = Depends(get_db)):
    """Refresh access token."""
    # Decode refresh token
    payload = decode_token(request.refresh_token)
    if not payload or payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"code": "INVALID_TOKEN", "message": "Invalid refresh token"}}
        )
    
    # Get user
    user_id = payload.get("user_id")
    user = UserRepository.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"code": "USER_NOT_FOUND", "message": "User not found"}}
        )
    
    # Create new tokens
    access_token = create_access_token(user.id, user.email, user.role)
    refresh_token = create_refresh_token(user.id)
    
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token
    )


@app.post("/v1/auth/pat", response_model=PATResponse)
async def create_pat(request_obj: Request, request: PATRequest, db: Session = Depends(get_db)):
    """Create Personal Access Token."""
    # Verify internal token
    await verify_internal_token(request_obj)
    
    # Get user_id from request state (set by verify_internal_token)
    user_id = request_obj.state.user_id
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"code": "MISSING_USER_CONTEXT", "message": "User context not found"}}
        )
    
    user_id = int(user_id)
    
    # Generate random token
    token = f"sk_live_{secrets.token_urlsafe(32)}"
    token_hash = hash_password(token)
    
    # Calculate expiration
    expires_at = datetime.utcnow() + timedelta(days=request.expires_in_days)
    
    # Create token in database
    api_token = APITokenRepository.create_token(
        db, user_id, token_hash, request.name, expires_at
    )
    
    logger.info("pat_created", user_id=user_id, token_id=api_token.id)
    
    return PATResponse(
        id=api_token.id,
        name=api_token.name,
        token=token,  # Only returned on creation
        expires_at=api_token.expires_at,
        created_at=api_token.created_at
    )


@app.get("/v1/auth/pat")
async def list_pats(request: Request, db: Session = Depends(get_db)):
    """List user's PAT tokens."""
    # Verify internal token
    await verify_internal_token(request)
    
    # Get user_id from request state
    user_id = request.state.user_id
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"code": "MISSING_USER_CONTEXT", "message": "User context not found"}}
        )
    
    user_id = int(user_id)
    
    tokens = APITokenRepository.get_user_tokens(db, user_id)
    
    return {
        "data": [
            {
                "id": t.id,
                "name": t.name,
                "expires_at": t.expires_at,
                "last_used_at": t.last_used_at,
                "created_at": t.created_at
            }
            for t in tokens
        ]
    }


@app.delete("/v1/auth/pat/{token_id}")
async def revoke_pat(request: Request, token_id: int, db: Session = Depends(get_db)):
    """Revoke PAT token."""
    # Verify internal token
    await verify_internal_token(request)
    
    # Get user_id from request state
    user_id = request.state.user_id
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"code": "MISSING_USER_CONTEXT", "message": "User context not found"}}
        )
    
    user_id = int(user_id)
    
    # Verify token belongs to user
    token = APITokenRepository.get_token_by_id(db, token_id)
    if not token or token.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "TOKEN_NOT_FOUND", "message": "Token not found"}}
        )
    
    APITokenRepository.delete_token(db, token_id)
    
    logger.info("pat_revoked", user_id=user_id, token_id=token_id)
    
    return {"data": {"message": "Token revoked"}}


@app.get("/v1/auth/me")
async def get_current_user(request: Request, db: Session = Depends(get_db)):
    """Get current user info."""
    # Verify internal token
    await verify_internal_token(request)
    
    # Get user_id from request state
    user_id = request.state.user_id
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"code": "MISSING_USER_CONTEXT", "message": "User context not found"}}
        )
    
    user_id = int(user_id)
    
    user = UserRepository.get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "USER_NOT_FOUND", "message": "User not found"}}
        )
    
    return {
        "data": {
            "id": user.id,
            "email": user.email,
            "role": user.role,
            "created_at": user.created_at
        }
    }
