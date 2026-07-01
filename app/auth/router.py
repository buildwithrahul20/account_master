from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import create_access_token
from app.auth.schemas import LoginRequest, TokenResponse
from app.database import get_db
from app.identity.models import User, UserRole
from app.master.cost_centers.models import CostCenter
from app.master.employees.models import Employee
from app.shared.password import verify_password
from app.shared.schemas import ApiResponse, success_response

router = APIRouter()

def _is_account_manager(designation: str | None) -> bool:
    # Accepts "Account Manager", "ACCOUNT_MANAGER", "account manager", etc.
    return bool(designation) and designation.strip().lower().replace("_", " ") == "account manager"


@router.post("/login", response_model=ApiResponse)
async def login(request: LoginRequest, db: AsyncSession = Depends(get_db)):
    # Authenticate from employees table
    emp_result = await db.execute(
        select(Employee, CostCenter.name.label("cost_center_name"))
        .outerjoin(CostCenter, Employee.cost_center_id == CostCenter.id)
        .where(Employee.email == request.email)
    )
    row = emp_result.first()

    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    emp, cost_center_name = row

    if not emp.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    if not _is_account_manager(emp.designation):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access restricted to Account Managers only",
        )

    if not verify_password(request.password, emp.password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    # Fetch roles from UserRole (linked via shared User record)
    roles: list[str] = []
    user_result = await db.execute(select(User).where(User.email == request.email))
    user = user_result.scalar_one_or_none()
    if user:
        role_rows = await db.execute(
            select(UserRole.module, UserRole.role).where(UserRole.user_id == user.user_id)
        )
        roles = [f"{module}:{role}" for module, role in role_rows.all()]

    token = create_access_token({
        "sub": emp.employee_code,
        "email": emp.email,
        "roles": roles,
        "employee_id": emp.id,
        "name": f"{emp.first_name} {emp.last_name}",
        "role": emp.designation.strip().upper().replace(" ", "_") if emp.designation else None,
        "designation": emp.designation,
        "department": emp.department,
        "cost_center_id": emp.cost_center_id,
        "region": emp.region,
    })

    return success_response(TokenResponse(
        access_token=token,
        name=f"{emp.first_name} {emp.last_name}",
        role=roles[0] if roles else None,
        region=emp.region,
        designation=emp.designation,
        department=emp.department,
        employee_code=emp.employee_code,
    ).model_dump())
