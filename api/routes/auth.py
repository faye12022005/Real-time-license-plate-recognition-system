"""Authentication API routes."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm

from src.auth.dependencies import get_current_user, get_client_info, require_admin, require_guard_or_admin
from src.auth.jwt import create_access_token, ACCESS_TOKEN_EXPIRE_MINUTES
from src.auth.models import LoginRequest, Token, User, UserCreate, UserUpdate
from src.auth.repository import (
    authenticate_user,
    create_user,
    delete_user,
    get_user,
    get_user_by_username,
    list_audit_logs,
    list_users,
    update_user,
    audit_log,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=Token)
async def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
):
    """Đăng nhập lấy access token (JWT)."""
    user = authenticate_user(form_data.username, form_data.password)
    if not user:
        ip, ua = get_client_info(request)
        audit_log(
            "LOGIN_FAILED",
            user_id=None,
            entity_type="auth",
            entity_id=form_data.username,
            details={"reason": "invalid_credentials"},
            ip_address=ip,
            user_agent=ua,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sai tên đăng nhập hoặc mật khẩu",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = create_access_token(
        data={"sub": user.id, "username": user.username, "role": user.role},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    )

    ip, ua = get_client_info(request)
    audit_log(
        "LOGIN_SUCCESS",
        user_id=user.id,
        entity_type="auth",
        entity_id=user.id,
        details={"username": user.username, "role": user.role},
        ip_address=ip,
        user_agent=ua,
    )

    return Token(
        access_token=access_token,
        token_type="bearer",
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.get("/me", response_model=User)
async def get_me(current_user: User = Depends(get_current_user)):
    """Thông tin user hiện tại."""
    return current_user


@router.post("", response_model=User, status_code=status.HTTP_201_CREATED)
async def create_user_endpoint(
    request: Request,
    user_data: UserCreate,
    current_user: User = Depends(require_admin),
):
    """Tạo user mới (chỉ ADMIN)."""
    existing = get_user_by_username(user_data.username)
    if existing:
        raise HTTPException(status_code=409, detail="Tên đăng nhập đã tồn tại")

    new_user = create_user(user_data)

    ip, ua = get_client_info(request)
    audit_log(
        "USER_CREATED",
        user_id=current_user.id,
        entity_type="user",
        entity_id=new_user.id,
        details={"username": new_user.username, "role": new_user.role, "created_by": current_user.username},
        ip_address=ip,
        user_agent=ua,
    )

    return new_user


@router.get("", response_model=list[User])
async def list_users_endpoint(
    limit: int = 100,
    offset: int = 0,
    role: str | None = None,
    current_user: User = Depends(require_admin),
):
    """Danh sách user (chỉ ADMIN)."""
    return list_users(limit=limit, offset=offset, role=role)


@router.get("/{user_id}", response_model=User)
async def get_user_endpoint(
    user_id: str,
    current_user: User = Depends(require_admin),
):
    """Chi tiết user (chỉ ADMIN)."""
    user = get_user(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Không tìm thấy user")
    return user


@router.patch("/{user_id}", response_model=User)
async def update_user_endpoint(
    request: Request,
    user_id: str,
    user_data: UserUpdate,
    current_user: User = Depends(require_admin),
):
    """Cập nhật user (chỉ ADMIN)."""
    user = get_user(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Không tìm thấy user")

    # Không cho phép tự hạ cấp chính mình
    if user_id == current_user.id and user_data.role and user_data.role != "ADMIN":
        raise HTTPException(status_code=400, detail="Không thể tự thay đổi quyền của chính mình")

    updated = update_user(user_id, user_data)

    ip, ua = get_client_info(request)
    audit_log(
        "USER_UPDATED",
        user_id=current_user.id,
        entity_type="user",
        entity_id=user_id,
        details={"updated_fields": list(user_data.model_dump(exclude_unset=True).keys()), "by": current_user.username},
        ip_address=ip,
        user_agent=ua,
    )

    return updated


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user_endpoint(
    request: Request,
    user_id: str,
    current_user: User = Depends(require_admin),
):
    """Xóa user (chỉ ADMIN)."""
    if user_id == current_user.id:
        raise HTTPException(status_code=400, detail="Không thể tự xóa chính mình")

    user = get_user(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Không tìm thấy user")

    deleted = delete_user(user_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Không tìm thấy user")

    ip, ua = get_client_info(request)
    audit_log(
        "USER_DELETED",
        user_id=current_user.id,
        entity_type="user",
        entity_id=user_id,
        details={"deleted_username": user.username, "by": current_user.username},
        ip_address=ip,
        user_agent=ua,
    )


# --- Audit log endpoints ---

@router.get("/audit/logs", response_model=list[dict])
async def list_audit_logs_endpoint(
    limit: int = 100,
    offset: int = 0,
    user_id: str | None = None,
    action: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    current_user: User = Depends(require_admin),
):
    """Xem nhật ký thao tác (chỉ ADMIN)."""
    return list_audit_logs(
        limit=limit,
        offset=offset,
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        start_date=start_date,
        end_date=end_date,
    )