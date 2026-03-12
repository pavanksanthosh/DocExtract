"""Database repositories for job service."""
import structlog
from sqlalchemy.orm import Session, joinedload
from typing import Optional, List, Tuple

from shared.database.models import Job, Batch, InvoiceResult, InvoiceLineItem

logger = structlog.get_logger()


class JobRepository:
    """Repository for job database operations."""
    
    @staticmethod
    def get_job_by_id(db: Session, job_id: str, user_id: int) -> Optional[Job]:
        """
        Get job by ID for specific user.
        
        Args:
            db: Database session
            job_id: Job identifier
            user_id: User ID (for security filtering)
            
        Returns:
            Job if found, None otherwise
        """
        return db.query(Job).filter(
            Job.job_id == job_id,
            Job.user_id == user_id
        ).options(
            joinedload(Job.result).joinedload(InvoiceResult.line_items)
        ).first()
    
    @staticmethod
    def list_user_jobs(
        db: Session,
        user_id: int,
        page: int = 1,
        limit: int = 50,
        status: Optional[str] = None
    ) -> Tuple[List[Job], int]:
        """
        List jobs for user with pagination.
        
        Args:
            db: Database session
            user_id: User ID
            page: Page number (1-indexed)
            limit: Items per page
            status: Optional status filter
            
        Returns:
            Tuple of (jobs list, total count)
        """
        query = db.query(Job).filter(Job.user_id == user_id)
        
        if status:
            query = query.filter(Job.status == status)
        
        # Get total count
        total = query.count()
        
        # Apply pagination
        offset = (page - 1) * limit
        jobs = query.order_by(Job.created_at.desc()).offset(offset).limit(limit).all()
        
        return jobs, total


class BatchRepository:
    """Repository for batch database operations."""
    
    @staticmethod
    def get_batch_by_id(db: Session, batch_id: str, user_id: int) -> Optional[Batch]:
        """
        Get batch by ID for specific user.
        
        Args:
            db: Database session
            batch_id: Batch identifier
            user_id: User ID (for security filtering)
            
        Returns:
            Batch if found, None otherwise
        """
        return db.query(Batch).filter(
            Batch.batch_id == batch_id,
            Batch.user_id == user_id
        ).first()
    
    @staticmethod
    def get_batch_jobs(db: Session, batch_id: int, user_id: int) -> List[Job]:
        """
        Get all jobs in a batch.
        
        Args:
            db: Database session
            batch_id: Batch database ID
            user_id: User ID (for security filtering)
            
        Returns:
            List of jobs
        """
        return db.query(Job).filter(
            Job.batch_id == batch_id,
            Job.user_id == user_id
        ).options(
            joinedload(Job.result).joinedload(InvoiceResult.line_items)
        ).all()
