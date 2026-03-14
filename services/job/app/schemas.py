"""Pydantic schemas for job service."""
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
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


class QualityIssueResponse(BaseModel):
    """Quality issue response schema."""
    type: str
    severity: str
    value: float
    threshold: float
    message: str
    correctable: bool = False


class QualityResponse(BaseModel):
    """Quality assessment response schema."""
    passed: bool
    metrics: Optional[Dict[str, float]] = None
    issues: List[QualityIssueResponse] = []
    short_circuited: bool = False
    short_circuit_reason: Optional[str] = None


class JobResponse(BaseModel):
    """Job response schema."""
    job_id: str
    filename: str
    status: str
    error_message: Optional[str]
    created_at: datetime
    completed_at: Optional[datetime]
    result: Optional[InvoiceResultResponse]
    quality: Optional[QualityResponse] = None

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
