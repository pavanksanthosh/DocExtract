"""Pydantic schemas for job service."""
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime, date
from decimal import Decimal


class LineItemResponse(BaseModel):
    """Line item response schema."""
    description: Optional[str]
    quantity: Optional[Decimal]
    unit_price: Optional[Decimal]
    total: Optional[Decimal]
    
    class Config:
        from_attributes = True


class InvoiceResultResponse(BaseModel):
    """Invoice result response schema."""
    invoice_number: Optional[str]
    date: Optional[date]
    vendor: Optional[str]
    total: Optional[Decimal]
    currency: Optional[str]
    confidence: Optional[Decimal]
    line_items: List[LineItemResponse] = []
    extra_fields: Optional[dict] = None
    validation_errors: Optional[List[str]] = None
    
    class Config:
        from_attributes = True


class JobResponse(BaseModel):
    """Job response schema."""
    job_id: str
    filename: str
    status: str
    error_message: Optional[str]
    created_at: datetime
    completed_at: Optional[datetime]
    result: Optional[InvoiceResultResponse]
    
    class Config:
        from_attributes = True


class BatchResponse(BaseModel):
    """Batch response schema."""
    batch_id: str
    total_files: int
    completed: int
    failed: int
    status: str
    created_at: datetime
    
    class Config:
        from_attributes = True


class JobListResponse(BaseModel):
    """Job list response schema."""
    jobs: List[JobResponse]
    total: int
    page: int
    limit: int
