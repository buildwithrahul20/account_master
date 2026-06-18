from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field

EmploymentType = Literal["FULL_TIME", "PART_TIME", "CONTRACT", "INTERN"]


class CreateEmployeeRequest(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    phone: Optional[str] = Field(None, max_length=20)
    profile_photo_url: Optional[str] = Field(None, max_length=500)
    department: Optional[str] = Field(None, max_length=100)
    designation: Optional[str] = Field(None, max_length=100)
    employment_type: EmploymentType = "FULL_TIME"
    joining_date: date
    exit_date: Optional[date] = None
    basic_salary: Decimal = Field(default=Decimal("0"), ge=0)
    bank_account_no: Optional[str] = Field(None, max_length=50)
    bank_name: Optional[str] = Field(None, max_length=100)
    ifsc_code: Optional[str] = Field(None, max_length=20)
    cost_center_id: Optional[int] = None
    site_id: Optional[int] = None
    branch_id: Optional[int] = None
    password: str = Field(..., min_length=6, max_length=255)
    region: str = Field(..., max_length=50)
    is_active: bool = True


class UpdateEmployeeRequest(BaseModel):
    first_name: Optional[str] = Field(None, min_length=1, max_length=100)
    last_name: Optional[str] = Field(None, min_length=1, max_length=100)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(None, max_length=20)
    profile_photo_url: Optional[str] = Field(None, max_length=500)
    department: Optional[str] = Field(None, max_length=100)
    designation: Optional[str] = Field(None, max_length=100)
    employment_type: Optional[EmploymentType] = None
    joining_date: Optional[date] = None
    exit_date: Optional[date] = None
    basic_salary: Optional[Decimal] = Field(None, ge=0)
    bank_account_no: Optional[str] = Field(None, max_length=50)
    bank_name: Optional[str] = Field(None, max_length=100)
    ifsc_code: Optional[str] = Field(None, max_length=20)
    cost_center_id: Optional[int] = None
    site_id: Optional[int] = None
    branch_id: Optional[int] = None
    password: Optional[str] = Field(None, min_length=6, max_length=255)
    region: Optional[str] = Field(None, max_length=50)
    is_active: Optional[bool] = None


class EmployeeResponse(BaseModel):
    id: int
    employee_code: str
    first_name: str
    last_name: str
    email: str
    phone: Optional[str]
    profile_photo_url: Optional[str]
    department: Optional[str]
    designation: Optional[str]
    employment_type: str
    joining_date: date
    exit_date: Optional[date]
    basic_salary: float
    bank_account_no: Optional[str]
    bank_name: Optional[str]
    ifsc_code: Optional[str]
    cost_center_id: Optional[int]
    site_id: Optional[int]
    branch_id: Optional[int]
    region: Optional[str]
    is_active: bool
    created_at: datetime
    updated_at: datetime


class EmployeeListResponse(BaseModel):
    items: list[EmployeeResponse]
    currentPage: int
    totalPages: int
    totalItems: int
    limit: int
    hasNextPage: bool
    hasPreviousPage: bool


class DeleteEmployeeResponse(BaseModel):
    deletedCount: int
    message: str
