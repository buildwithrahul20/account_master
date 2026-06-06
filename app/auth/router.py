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


@router.post("/login", response_model=ApiResponse)
async def login(request: LoginRequest, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).where(User.email == request.email))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active or not verify_password(request.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )
    role_rows = await db.execute(
        select(UserRole.module, UserRole.role).where(UserRole.user_id == user.user_id)
    )
    roles = [f"{module}:{role}" for module, role in role_rows.all()]
    token = create_access_token({
        "sub": user.user_id,
        "email": user.email,
        "roles": roles,
    })

    emp_result = await db.execute(
        select(Employee, CostCenter.name)
        .outerjoin(CostCenter, Employee.cost_center_id == CostCenter.id)
        .where(Employee.email == user.email)
    )
    row = emp_result.first()
    name = region = role = None
    if row:
        emp, cost_center_name = row
        name = f"{emp.first_name} {emp.last_name}"
        region = cost_center_name
    if roles:
        role = roles[0]

    return success_response(TokenResponse(
        access_token=token,
        name=name,
        role=role,
        region=region,
    ).model_dump())
