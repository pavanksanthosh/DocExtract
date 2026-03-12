"""Database repositories for upload service."""
import structlog
from sqlalchemy.orm import Session
from datetime import datetime
import secrets

from shared.database.models import Job, Batch

logger = structlog.get_logger()


class JobRepository:
    """Repository for job database operations."""
    
    @staticmethod
    def generate_job_id() -> str:
        """Generate unique job ID."""
        return f"inv_{secrets.token_urlsafe(16)}"
    
    @staticmethod
    def create_job(
        db: Session,
        job_id: str,
        user_id: int,
        filename: str,
        s3_key: str,
        batch_id: int = None
    ) -> Job:
        """
        Create new job record.
        
        Args:
            db: Database session
            job_id: Unique job identifier
            user_id: User ID
            filename: Original filename
            s3_key: S3 object key
            batch_id: Optional batch ID
            
        Returns:
            Created job
        """
        job = Job(
            job_id=job_id,
            user_id=user_id,
            filename=filename,
            s3_key=s3_key,
            batch_id=batch_id,
            status="pending"
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        
        logger.info(
            "job_created",
            job_id=job_id,
            user_id=user_id,
            filename=filename
        )
        
        return job


class BatchRepository:
    """Repository for batch database operations."""
    
    @staticmethod
    def generate_batch_id() -> str:
        """Generate unique batch ID."""
        return f"batch_{secrets.token_urlsafe(16)}"
    
    @staticmethod
    def create_batch(
        db: Session,
        batch_id: str,
        user_id: int,
        total_files: int
    ) -> Batch:
        """
        Create new batch record.
        
        Args:
            db: Database session
            batch_id: Unique batch identifier
            user_id: User ID
            total_files: Total number of files in batch
            
        Returns:
            Created batch
        """
        batch = Batch(
            batch_id=batch_id,
            user_id=user_id,
            total_files=total_files,
            status="processing"
        )
        db.add(batch)
        db.commit()
        db.refresh(batch)
        
        logger.info(
            "batch_created",
            batch_id=batch_id,
            user_id=user_id,
            total_files=total_files
        )
        
        return batch
