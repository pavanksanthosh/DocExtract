"""Pydantic schemas for auth service."""
from pydantic import BaseModel, EmailStr, Field
from typing import Optional
from datetime import datetime


class SignupRequest(BaseModel):
    email: EmailStr
    password: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class PATRequest(BaseModel):
    name: str
    expires_in_days: int = Field(default=90, ge=1, le=365, description="Token expiry in days (1-365)")


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class PATResponse(BaseModel):
    id: int
    name: str
    token: Optional[str] = None  # Only returned on creation
    expires_at: Optional[datetime]
    created_at: datetime


class UserResponse(BaseModel):
    id: int
    email: str
    role: str
    created_at: datetime
