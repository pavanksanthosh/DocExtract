"""Rate limiting middleware for API server."""
import time
from collections import defaultdict
from typing import Dict, Tuple

import structlog
from fastapi import HTTPException, status, Request
from starlette.middleware.base import BaseHTTPMiddleware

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
        # Skip rate limiting for health checks
        if request.url.path in ["/health", "/ready", "/docs", "/redoc", "/openapi.json"]:
            return await call_next(request)
        
        # Get user from request state (set by auth middleware)
        user = getattr(request.state, "user", None)
        
        if user:
            user_id = str(user.id)
            is_allowed, retry_after = rate_limiter.is_allowed(user_id)
            
            if not is_allowed:
                logger.warning(
                    "rate_limit_exceeded",
                    user_id=user_id,
                    path=request.url.path,
                    retry_after=retry_after
                )
                
                return HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail={
                        "error": {
                            "code": "RATE_LIMIT_EXCEEDED",
                            "message": "Too many requests. Please try again later.",
                        }
                    },
                    headers={"Retry-After": str(retry_after)}
                )
        
        response = await call_next(request)
        return response
