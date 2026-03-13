"""Rate limiting middleware for API server."""
import json
import time
from collections import defaultdict
from typing import Dict, Tuple, Optional

import structlog
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.middleware.auth import decode_token

logger = structlog.get_logger()


class RateLimiter:
    """Simple in-memory rate limiter."""
    
    def __init__(self, requests_per_minute: int = 100):
        self.requests_per_minute = requests_per_minute
        self.window_size = 60  # 1 minute in seconds
        self.requests: Dict[str, list] = defaultdict(list)
    
    def is_allowed(self, user_id: str) -> Tuple[bool, int]:
        """
        Check if request is allowed for user.
        
        Args:
            user_id: User identifier
            
        Returns:
            Tuple of (is_allowed, retry_after_seconds)
        """
        now = time.time()
        
        # Clean old requests outside the window
        self.requests[user_id] = [
            req_time for req_time in self.requests[user_id]
            if now - req_time < self.window_size
        ]
        
        # Check if limit exceeded
        if len(self.requests[user_id]) >= self.requests_per_minute:
            # Calculate retry after (time until oldest request expires)
            oldest_request = self.requests[user_id][0]
            retry_after = int(self.window_size - (now - oldest_request)) + 1
            return False, retry_after
        
        # Add current request
        self.requests[user_id].append(now)
        return True, 0


# Global rate limiter instance
rate_limiter = RateLimiter(requests_per_minute=100)


def extract_user_id_from_request(request: Request) -> Optional[str]:
    """
    Extract user ID from Authorization header.
    
    Args:
        request: HTTP request
        
    Returns:
        User ID string or None
    """
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        return None
    
    token = auth_header.replace("Bearer ", "")
    payload = decode_token(token)
    
    if payload and payload.get("user_id"):
        return str(payload.get("user_id"))
    
    return None


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Middleware to enforce rate limiting per user."""
    
    async def dispatch(self, request: Request, call_next):
        """
        Process request and enforce rate limiting.
        
        Args:
            request: HTTP request
            call_next: Next middleware/handler
            
        Returns:
            HTTP response
        """
        # Skip rate limiting for health checks and docs
        if request.url.path in ["/health", "/ready", "/docs", "/redoc", "/openapi.json"]:
            return await call_next(request)
        
        # Extract user ID from token
        user_id = extract_user_id_from_request(request)
        
        if user_id:
            is_allowed, retry_after = rate_limiter.is_allowed(user_id)
            
            if not is_allowed:
                logger.warning(
                    "rate_limit_exceeded",
                    user_id=user_id,
                    path=request.url.path,
                    retry_after=retry_after
                )
                
                # Return proper JSONResponse instead of HTTPException
                return JSONResponse(
                    status_code=429,
                    content={
                        "error": {
                            "code": "RATE_LIMIT_EXCEEDED",
                            "message": "Too many requests. Please try again later.",
                        }
                    },
                    headers={"Retry-After": str(retry_after)}
                )
        
        response = await call_next(request)
        return response
