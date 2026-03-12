"""Authentication middleware for API server."""
import uuid
from typing import Optional

import structlog
from fastapi import Depends, HTTPException, status, Header
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt

from app.config import settings

logger = structlog.get_logger()

# HTTP Bearer scheme for JWT tokens
security = HTTPBearer()


class User:
    """User model for request context."""
    def __init__(self, user_id: int, email: str, role: str):
        self.id = user_id
        self.email = email
        self.role = role


def decode_token(token: str) -> Optional[dict]:
    """
    Decode and validate JWT token.
    
    Args:
        token: JWT token string
        
    Returns:
        Token payload if valid, None otherwise
    """
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM]
        )
        return payload
    except JWTError as e:
        logger.warning("jwt_decode_error", error=str(e))
        return None


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> User:
    """
    Get current user from JWT token.
    Validates token and extracts user context.
    
    Args:
        credentials: HTTP authorization credentials
        
    Returns:
        Current user
        
    Raises:
        HTTPException: If token is invalid
    """
    token = credentials.credentials
    
    # Decode token
    payload = decode_token(token)
    if not payload:
        logger.warning("invalid_token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": {
                    "code": "INVALID_TOKEN",
                    "message": "Could not validate credentials",
                }
            },
        )
    
    # Check token type
    if payload.get("type") != "access":
        logger.warning("wrong_token_type", token_type=payload.get("type"))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": {
                    "code": "INVALID_TOKEN",
                    "message": "Invalid token type",
                }
            },
        )
    
    # Extract user info
    user_id = payload.get("user_id")
    email = payload.get("email")
    role = payload.get("role", "user")
    
    if not user_id or not email:
        logger.warning("missing_user_info_in_token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": {
                    "code": "INVALID_TOKEN",
                    "message": "Invalid token payload",
                }
            },
        )
    
    return User(user_id=user_id, email=email, role=role)


async def get_current_user_optional(
    authorization: Optional[str] = Header(None),
) -> Optional[User]:
    """
    Get current user from JWT token (optional).
    Returns None if no valid token provided.
    
    Args:
        authorization: Authorization header
        
    Returns:
        Current user or None
    """
    if not authorization:
        return None
    
    # Check if it's a Bearer token
    if not authorization.startswith("Bearer "):
        return None
    
    token = authorization.replace("Bearer ", "")
    
    # Try to decode
    payload = decode_token(token)
    if payload and payload.get("type") == "access":
        user_id = payload.get("user_id")
        email = payload.get("email")
        role = payload.get("role", "user")
        
        if user_id and email:
            return User(user_id=user_id, email=email, role=role)
    
    return None


async def get_current_admin_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """
    Get current user and verify admin role.
    
    Args:
        current_user: Current user from token
        
    Returns:
        Current user if admin
        
    Raises:
        HTTPException: If user is not admin
    """
    if current_user.role != "admin":
        logger.warning("insufficient_permissions", user_id=current_user.id, role=current_user.role)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": {
                    "code": "INSUFFICIENT_PERMISSIONS",
                    "message": "Admin access required",
                }
            },
        )
    
    return current_user


def generate_request_id() -> str:
    """
    Generate unique request ID for tracing.
    
    Returns:
        Unique request ID
    """
    return f"req_{uuid.uuid4().hex[:12]}"
