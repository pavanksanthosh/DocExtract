"""Pydantic schemas for config service."""
from pydantic import BaseModel
from typing import Dict, Any, Optional
from datetime import datetime


class ConfigUpdateRequest(BaseModel):
    """Request for updating system configuration."""
    config: Dict[str, Any]


class LLMKeyRequest(BaseModel):
    """Request for adding LLM API key."""
    key: str
    provider: str


class LLMKeyResponse(BaseModel):
    """Response for LLM API key."""
    id: int
    provider: str
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True
