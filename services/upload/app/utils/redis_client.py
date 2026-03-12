"""Redis client for job queue."""
import structlog
import redis
from typing import Dict, Any

from app.config import settings

logger = structlog.get_logger()


class RedisClient:
    """Redis client for job queue operations."""
    
    def __init__(self):
        """Initialize Redis client."""
        self.client = redis.Redis(
            host=settings.REDIS_HOST,
            port=settings.REDIS_PORT,
            decode_responses=True
        )
        self._test_connection()
    
    def _test_connection(self):
        """Test Redis connection."""
        try:
            self.client.ping()
            logger.info("redis_connection_established")
        except redis.ConnectionError as e:
            logger.error("redis_connection_failed", error=str(e))
            raise
    
    def push_job_to_queue(self, job_data: Dict[str, Any]) -> str:
        """
        Push job to Redis Stream.
        
        Args:
            job_data: Job data dictionary
            
        Returns:
            Message ID from Redis
            
        Raises:
            redis.RedisError: If push fails
        """
        try:
            message_id = self.client.xadd(
                "invoice:jobs",
                job_data
            )
            logger.info(
                "job_pushed_to_queue",
                job_id=job_data.get("job_id"),
                message_id=message_id
            )
            return message_id
        except redis.RedisError as e:
            logger.error(
                "redis_push_failed",
                job_id=job_data.get("job_id"),
                error=str(e)
            )
            raise


# Global Redis client instance
redis_client = RedisClient()
