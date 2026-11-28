"""Pydantic models for Payment & Barrier control."""

from datetime import datetime
from typing import Optional, Literal
from pydantic import BaseModel, Field


class BarrierDevice(BaseModel):
    id: str
    name: str
    device_type: Literal["SERIAL", "TCP", "HTTP", "MOCK"] = "MOCK"
    connection_config: dict = Field(default_factory=dict)
    gate_name: Optional[str] = None
    camera_id: Optional[str] = None
    is_active: int = 1
    last_status: Optional[str] = None
    last_heartbeat: Optional[str] = None
    created_at: str
    updated_at: str

    class Config:
        from_attributes = True


class BarrierDeviceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    device_type: Literal["SERIAL", "TCP", "HTTP", "MOCK"] = "MOCK"
    connection_config: dict = Field(default_factory=dict)
    gate_name: Optional[str] = None
    camera_id: Optional[str] = None
    is_active: int = 1


class BarrierDeviceUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=64)
    device_type: Optional[Literal["SERIAL", "TCP", "HTTP", "MOCK"]] = None
    connection_config: Optional[dict] = None
    gate_name: Optional[str] = None
    camera_id: Optional[str] = None
    is_active: Optional[int] = Field(None, ge=0, le=1)


class BarrierCommand(BaseModel):
    action: Literal["OPEN", "CLOSE", "STATUS"]
    barrier_id: str
    session_id: Optional[str] = None
    reason: Optional[str] = None


class BarrierStatus(BaseModel):
    barrier_id: str
    is_open: bool
    success: bool = True
    last_action: Optional[str] = None
    last_action_at: Optional[str] = None
    error: Optional[str] = None


class PaymentMethod(BaseModel):
    id: str
    name: str
    method_type: Literal["CASH", "QR_CODE", "CARD", "RFID", "MONTHLY_PASS", "FREE"]
    is_active: int = 1
    config: dict = Field(default_factory=dict)
    created_at: str
    updated_at: str

    class Config:
        from_attributes = True


class PaymentRequest(BaseModel):
    session_id: str
    amount_vnd: int = Field(..., ge=0)
    method_id: str
    barrier_id: Optional[str] = None
    plate_number: Optional[str] = None
    metadata: dict = Field(default_factory=dict)


class PaymentResult(BaseModel):
    success: bool
    transaction_id: Optional[str] = None
    amount_vnd: int = 0
    method_id: str
    paid_at: Optional[str] = None
    error: Optional[str] = None
    external_ref: Optional[str] = None


class PaymentTransaction(BaseModel):
    id: str
    session_id: str
    amount_vnd: int
    method_id: str
    method_name: str
    status: Literal["PENDING", "COMPLETED", "FAILED", "REFUNDED"] = "PENDING"
    external_ref: Optional[str] = None
    barrier_id: Optional[str] = None
    plate_number: Optional[str] = None
    metadata: dict = Field(default_factory=dict)
    paid_at: Optional[str] = None
    created_at: str
    updated_at: str

    class Config:
        from_attributes = True


class PaymentTransactionCreate(BaseModel):
    session_id: str
    amount_vnd: int = Field(..., ge=0)
    method_id: str
    barrier_id: Optional[str] = None
    plate_number: Optional[str] = None
    metadata: dict = Field(default_factory=dict)


class PaymentTransactionUpdate(BaseModel):
    status: Optional[Literal["PENDING", "COMPLETED", "FAILED", "REFUNDED"]] = None
    external_ref: Optional[str] = None
    paid_at: Optional[str] = None
    metadata: Optional[dict] = None


class BarrierEvent(BaseModel):
    id: str
    barrier_id: str
    action: Literal["OPEN", "CLOSE", "STATUS_CHECK", "AUTO_OPEN", "MANUAL_OPEN"]
    session_id: Optional[str] = None
    success: bool
    error: Optional[str] = None
    triggered_by: Optional[str] = None
    created_at: str

    class Config:
        from_attributes = True