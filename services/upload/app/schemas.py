"""Pydantic schemas for upload service."""
from pydantic import BaseModel
from typing import List


class UploadResponse(BaseModel):
    """Response for single file upload."""
    job_id: str
    filename: str
    status: str


class BulkUploadResponse(BaseModel):
    """Response for bulk file upload."""
    batch_id: str
    total_files: int
    jobs: List[UploadResponse]
