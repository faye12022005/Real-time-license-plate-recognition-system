"""Authentication & Authorization module for Smart ALPR 2.0."""

from .jwt import create_access_token, decode_access_token, get_password_hash, verify_password
from .dependencies import get_current_user, require_role, require_guard_or_admin, require_admin
from .models import User, UserCreate, UserUpdate, TokenData, UserRole
from .repository import create_user, get_user, get_user_by_username, list_users, update_user, delete_user, audit_log

__all__ = [
    "create_access_token",
    "decode_access_token",
    "get_password_hash",
    "verify_password",
    "get_current_user",
    "require_role",
    "require_guard_or_admin",
    "require_admin",
    "User",
    "UserCreate",
    "UserUpdate",
    "TokenData",
    "UserRole",
    "create_user",
    "get_user",
    "get_user_by_username",
    "list_users",
    "update_user",
    "delete_user",
    "audit_log",
]