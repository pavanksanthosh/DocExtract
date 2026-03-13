"""HTTP client for internal service communication."""
import asyncio
from typing import Optional, Dict, Any, Tuple

import httpx
import structlog

from app.config import settings
from app.middleware.auth import User

logger = structlog.get_logger()


class ServiceError(Exception):
    """Exception for service errors with status code preservation."""
    def __init__(self, status_code: int, detail: Dict[str, Any]):
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"Service error {status_code}: {detail}")


class InternalServiceClient:
    """HTTP client for calling internal services with retry logic."""
    
    def __init__(self):
        self.timeout = httpx.Timeout(30.0)
        self.max_retries = 3
        self.retry_delays = [1, 2, 4]  # Exponential backoff
    
    def _get_internal_headers(
        self,
        user: Optional[User],
        request_id: str
    ) -> Dict[str, str]:
        """
        Create internal headers for service-to-service communication.
        
        Args:
            user: Current user (if authenticated)
            request_id: Unique request identifier
            
        Returns:
            Dictionary of internal headers
        """
        headers = {
            "X-Request-ID": request_id,
            "X-Internal-Token": settings.INTERNAL_SERVICE_TOKEN,
        }
        
        if user:
            headers["X-User-ID"] = str(user.id)
            headers["X-User-Role"] = user.role
        
        return headers
    
    async def _make_request_with_retry(
        self,
        method: str,
        url: str,
        headers: Dict[str, str],
        **kwargs
    ) -> Tuple[int, Dict[str, Any]]:
        """
        Make HTTP request with retry logic.
        
        Args:
            method: HTTP method
            url: Request URL
            headers: Request headers
            **kwargs: Additional request parameters
            
        Returns:
            Tuple of (status_code, response_json)
            
        Raises:
            ServiceError: If request fails after retries
        """
        last_exception = None
        
        for attempt in range(self.max_retries):
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.request(
                        method=method,
                        url=url,
                        headers=headers,
                        **kwargs
                    )
                    
                    # Try to parse JSON response
                    try:
                        response_json = response.json()
                    except Exception:
                        response_json = {"message": response.text}
                    
                    # Return status code and response for all responses
                    # Let the caller decide how to handle different status codes
                    return response.status_code, response_json
                    
            except httpx.TimeoutException as e:
                last_exception = e
                if attempt < self.max_retries - 1:
                    delay = self.retry_delays[attempt]
                    logger.warning(
                        "internal_service_request_timeout_retrying",
                        url=url,
                        attempt=attempt + 1,
                        delay=delay
                    )
                    await asyncio.sleep(delay)
                    
            except httpx.HTTPError as e:
                last_exception = e
                logger.error(
                    "internal_service_request_error",
                    url=url,
                    error=str(e)
                )
                # Don't retry on connection errors, fail fast
                break
        
        logger.error(
            "internal_service_request_failed_all_retries",
            url=url,
            error=str(last_exception)
        )
        raise ServiceError(
            status_code=503,
            detail={"error": {"code": "SERVICE_UNAVAILABLE", "message": "Internal service unavailable"}}
        )
    
    async def call_service(
        self,
        method: str,
        service_url: str,
        path: str,
        user: Optional[User],
        request_id: str,
        **kwargs
    ) -> Tuple[int, Dict[str, Any]]:
        """
        Call internal service with authentication headers.
        
        Args:
            method: HTTP method (GET, POST, etc.)
            service_url: Base URL of the service
            path: API path
            user: Current user (if authenticated)
            request_id: Unique request identifier
            **kwargs: Additional request parameters (json, files, etc.)
            
        Returns:
            Tuple of (status_code, response_json)
            
        Raises:
            ServiceError: If request fails
        """
        url = f"{service_url}{path}"
        headers = self._get_internal_headers(user, request_id)
        
        # Merge with any additional headers
        if "headers" in kwargs:
            headers.update(kwargs.pop("headers"))
        
        logger.info(
            "calling_internal_service",
            method=method,
            url=url,
            request_id=request_id,
            user_id=user.id if user else None
        )
        
        return await self._make_request_with_retry(
            method=method,
            url=url,
            headers=headers,
            **kwargs
        )


# Global client instance
http_client = InternalServiceClient()
