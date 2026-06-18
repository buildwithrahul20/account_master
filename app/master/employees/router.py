from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_role
from app.auth.schemas import TokenPayload
from app.database import get_db
from app.shared.schemas import ApiResponse, success_response

from app.master.employees import service
from app.master.employees.schemas import CreateEmployeeRequest, UpdateEmployeeRequest

router = APIRouter()


@router.get("", response_model=ApiResponse)
async def list_employees(
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    search: str | None = Query(None, description="Search by name, email, code, or designation"),
    department: str | None = Query(None),
    employmentType: str | None = Query(None, pattern="^(FULL_TIME|PART_TIME|CONTRACT|INTERN)$"),
    includeInactive: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(require_role("org:admin", "org:ae")),
):
    """List employees with optional search, department, and employment type filters."""
    result = await service.list_employees(
        db,
        page=page,
        limit=limit,
        search=search,
        department=department,
        employment_type=employmentType,
        include_inactive=includeInactive,
    )
    return success_response(result.model_dump())


@router.get("/{employee_id}", response_model=ApiResponse)
async def get_employee(
    employee_id: int,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(require_role("org:admin", "org:ae")),
):
    """Fetch a single employee by ID."""
    employee = await service.get_employee(db, employee_id)
    return success_response(employee.model_dump())


@router.post("", response_model=ApiResponse, status_code=201)
async def create_employee(
    payload: CreateEmployeeRequest,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(require_role("org:admin", "org:ae")),
):
    """Create a new employee. employee_code is auto-generated in EMP0000001 format."""
    employee = await service.create_employee(db, payload)
    return success_response(employee.model_dump())


@router.put("/{employee_id}", response_model=ApiResponse)
async def update_employee(
    employee_id: int,
    payload: UpdateEmployeeRequest,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(require_role("org:admin", "org:ae")),
):
    """Update an employee. Only provided fields are changed."""
    employee = await service.update_employee(db, employee_id, payload)
    return success_response(employee.model_dump())


@router.delete("", response_model=ApiResponse)
async def delete_all_employees(
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(require_role("org:admin")),
):
    """Delete ALL employees from shared.employees. Restricted to org:admin."""
    result = await service.delete_all_employees(db)
    return success_response(result.model_dump())


@router.delete("/{employee_id}", response_model=ApiResponse)
async def delete_employee(
    employee_id: int,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(require_role("org:admin", "org:ae")),
):
    """Delete a single employee by ID."""
    result = await service.delete_employee(db, employee_id)
    return success_response(result.model_dump())
