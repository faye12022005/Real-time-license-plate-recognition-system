"""Pydantic models for authentication."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, EmailStr


class UserRole(str):
    ADMIN = "ADMIN"
    GUARD = "GUARD"
    VIEWER = "VIEWER"


class User(BaseModel):
    id: str
    username: str
    email: Optional[str] = None
    full_name: Optional[str] = None
    password_hash: Optional[str] = None
    role: str
    is_active: int = 1
    last_login_at: Optional[str] = None
    created_at: str
    updated_at: str

    class Config:
        from_attributes = True


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_]+$")
    email: Optional[EmailStr] = None
    full_name: Optional[str] = Field(None, max_length=128)
    password: str = Field(..., min_length=8, max_length=128)
    role: str = Field("GUARD", pattern=r"^(ADMIN|GUARD|VIEWER)$")


class UserUpdate(BaseModel):
    email: Optional[EmailStr] = None
    full_name: Optional[str] = Field(None, max_length=128)
    password: Optional[str] = Field(None, min_length=8, max_length=128)
    role: Optional[str] = Field(None, pattern=r"^(ADMIN|GUARD|VIEWER)$")
    is_active: Optional[int] = Field(None, ge=0, le=1)


class TokenData(BaseModel):
    sub: str
    username: str
    role: str
    exp: int


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class LoginRequest(BaseModel):
    username: str
    password: str