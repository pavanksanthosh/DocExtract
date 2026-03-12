"""HTTP client for internal service communication."""
import asyncio
from typing import Optional, Dict, Any

import httpx
import structlog

from app.config import settings
from app.middleware.auth import User

logger = structlog.get_logger()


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
    ) -> httpx.Response:
        """
        Make HTTP request with retry logic.
        
        Args:
            method: HTTP method
            url: Request URL
            headers: Request headers
            **kwargs: Additional request parameters
            
        Returns:
            HTTP response
            
        Raises:
            httpx.HTTPError: If all retries fail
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
                    response.raise_for_status()
                    return response
                    
            except (httpx.HTTPError, httpx.TimeoutException) as e:
                last_exception = e
                
                # Don't retry on 4xx errors (client errors)
                if isinstance(e, httpx.HTTPStatusError) and 400 <= e.response.status_code < 500:
                    raise
                
                # Retry on 5xx errors and timeouts
                if attempt < self.max_retries - 1:
                    delay = self.retry_delays[attempt]
                    logger.warning(
                        "internal_service_request_failed_retrying",
                        url=url,
                        attempt=attempt + 1,
                        delay=delay,
                        error=str(e)
                    )
                    await asyncio.sleep(delay)
                else:
                    logger.error(
                        "internal_service_request_failed_all_retries",
                        url=url,
                        error=str(e)
                    )
        
        raise last_exception
    
    async def call_service(
        self,
        method: str,
        service_url: str,
        path: str,
        user: Optional[User],
        request_id: str,
        **kwargs
    ) -> Dict[str, Any]:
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
            Response JSON
            
        Raises:
            httpx.HTTPError: If request fails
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
        
        response = await self._make_request_with_retry(
            method=method,
            url=url,
            headers=headers,
            **kwargs
        )
        
        return response.json()


# Global client instance
http_client = InternalServiceClient()
