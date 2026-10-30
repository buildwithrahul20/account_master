import math

from fastapi import HTTPException
from sqlalchemy import BigInteger, cast, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ledger.models import SubLedger
from app.master.accounts.models import Account
from app.master.employees.models import Employee
from app.shared.password import hash_password
from app.master.employees.schemas import (
    CreateEmployeeRequest,
    DeleteEmployeeResponse,
    EmployeeListResponse,
    EmployeeResponse,
    UpdateEmployeeRequest,
)

_EMPLOYEE_ADVANCE_GL = "A3001001"


async def _get_employee_advance_account_id(db: AsyncSession) -> int:
    result = await db.execute(select(Account).where(Account.gl_code == _EMPLOYEE_ADVANCE_GL))
    account = result.scalar_one_or_none()
    if account is None:
        raise HTTPException(
            status_code=500,
            detail=f"Parent account {_EMPLOYEE_ADVANCE_GL} not found in chart of accounts.",
        )
    return account.id


async def _next_employee_code(db: AsyncSession) -> str:
    # Numeric max, not string max: codes come in mixed widths (EMP004, EMP1003,
    # EMP0001004), and as strings "EMP1003" sorts above "EMP0001004", so the next
    # code collided with an existing one on every attempt.
    result = await db.execute(
        select(func.max(cast(func.substr(Employee.employee_code, 4), BigInteger)))
        .where(Employee.employee_code.op("~")(r"^EMP[0-9]+$"))
    )
    max_num = result.scalar()
    return f"EMP{(max_num or 0) + 1:07d}"


def _to_response(emp: Employee) -> EmployeeResponse:
    return EmployeeResponse(
        id=emp.id,
        employee_code=emp.employee_code,
        first_name=emp.first_name,
        last_name=emp.last_name,
        email=emp.email,
        phone=emp.phone,
        profile_photo_url=emp.profile_photo_url,
        department=emp.department,
        designation=emp.designation,
        employment_type=emp.employment_type,
        joining_date=emp.joining_date,
        exit_date=emp.exit_date,
        basic_salary=float(emp.basic_salary),
        bank_account_no=emp.bank_account_no,
        bank_name=emp.bank_name,
        ifsc_code=emp.ifsc_code,
        cost_center_id=emp.cost_center_id,
        site_id=emp.site_id,
        branch_id=emp.branch_id,
        region=emp.region,
        is_active=emp.is_active,
        created_at=emp.created_at,
        updated_at=emp.updated_at,
    )


async def list_employees(
    db: AsyncSession,
    page: int,
    limit: int,
    search: str | None,
    department: str | None,
    employment_type: str | None,
    include_inactive: bool,
) -> EmployeeListResponse:
    query = select(Employee)

    if not include_inactive:
        query = query.where(Employee.is_active == True)

    if search:
        pattern = f"%{search}%"
        query = query.where(
            or_(
                Employee.first_name.ilike(pattern),
                Employee.last_name.ilike(pattern),
                Employee.email.ilike(pattern),
                Employee.employee_code.ilike(pattern),
                Employee.designation.ilike(pattern),
            )
        )

    if department:
        query = query.where(Employee.department == department)

    if employment_type:
        query = query.where(Employee.employment_type == employment_type)

    count_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = count_result.scalar() or 0

    offset = (page - 1) * limit
    rows = await db.execute(query.order_by(Employee.employee_code).offset(offset).limit(limit))
    employees = rows.scalars().all()

    total_pages = max(1, math.ceil(total / limit))

    return EmployeeListResponse(
        items=[_to_response(e) for e in employees],
        currentPage=page,
        totalPages=total_pages,
        totalItems=total,
        limit=limit,
        hasNextPage=page < total_pages,
        hasPreviousPage=page > 1,
    )


async def get_employee(db: AsyncSession, employee_id: int) -> EmployeeResponse:
    result = await db.execute(select(Employee).where(Employee.id == employee_id))
    emp = result.scalar_one_or_none()
    if emp is None:
        raise HTTPException(status_code=404, detail=f"Employee {employee_id} not found.")
    return _to_response(emp)


async def create_employee(db: AsyncSession, payload: CreateEmployeeRequest) -> EmployeeResponse:
    account_id = await _get_employee_advance_account_id(db)
    hashed_password = hash_password(payload.password)

    for _ in range(5):
        employee_code = await _next_employee_code(db)

        employee = Employee(
            employee_code=employee_code,
            first_name=payload.first_name,
            last_name=payload.last_name,
            email=payload.email,
            phone=payload.phone,
            profile_photo_url=payload.profile_photo_url,
            department=payload.department,
            designation=payload.designation,
            employment_type=payload.employment_type,
            joining_date=payload.joining_date,
            exit_date=payload.exit_date,
            basic_salary=payload.basic_salary,
            bank_account_no=payload.bank_account_no,
            bank_name=payload.bank_name,
            ifsc_code=payload.ifsc_code,
            cost_center_id=payload.cost_center_id,
            site_id=payload.site_id,
            branch_id=payload.branch_id,
            username=payload.email,
            password=hashed_password,
            region=payload.region,
            is_active=payload.is_active,
        )

        db.add(employee)

        try:
            await db.flush()  # get employee.id; raises on duplicate employee_code
        except IntegrityError as exc:
            await db.rollback()
            if "uq_employees_employee_code" in str(exc):
                continue  # code was taken between our MAX read and this insert — retry
            raise

        sub_ledger = SubLedger(
            account_id=account_id,
            entity_type="EMPLOYEE",
            entity_id=str(employee.id),
            gl_code=f"A3001001001-EMP-{employee.id:03d}",
            name=f"Employee Advance - {employee.first_name} {employee.last_name}",
            is_active=True,
        )
        db.add(sub_ledger)

        await db.commit()
        await db.refresh(employee)
        return _to_response(employee)

    raise HTTPException(status_code=409, detail="Could not generate a unique employee code. Please try again.")


async def update_employee(
    db: AsyncSession, employee_id: int, payload: UpdateEmployeeRequest
) -> EmployeeResponse:
    result = await db.execute(select(Employee).where(Employee.id == employee_id))
    emp = result.scalar_one_or_none()
    if emp is None:
        raise HTTPException(status_code=404, detail=f"Employee {employee_id} not found.")

    updates = payload.model_dump(exclude_unset=True)
    if "password" in updates and updates["password"]:
        updates["password"] = hash_password(updates["password"])
    if "email" in updates:
        updates["username"] = updates["email"]
    for field, value in updates.items():
        setattr(emp, field, value)

    await db.commit()
    await db.refresh(emp)
    return _to_response(emp)


async def delete_employee(db: AsyncSession, employee_id: int) -> DeleteEmployeeResponse:
    result = await db.execute(select(Employee).where(Employee.id == employee_id))
    emp = result.scalar_one_or_none()
    if emp is None:
        raise HTTPException(status_code=404, detail=f"Employee {employee_id} not found.")

    emp.is_active = False

    await db.execute(
        update(SubLedger)
        .where(SubLedger.entity_type == "EMPLOYEE", SubLedger.entity_id == str(employee_id))
        .values(is_active=False)
    )

    await db.commit()
    return DeleteEmployeeResponse(deletedCount=1, message=f"Employee {emp.employee_code} deactivated.")


async def delete_all_employees(db: AsyncSession) -> DeleteEmployeeResponse:
    emp_result = await db.execute(
        update(Employee).where(Employee.is_active == True).values(is_active=False)
    )

    await db.execute(
        update(SubLedger)
        .where(SubLedger.entity_type == "EMPLOYEE", SubLedger.is_active == True)
        .values(is_active=False)
    )

    await db.commit()
    count = emp_result.rowcount
    return DeleteEmployeeResponse(deletedCount=count, message=f"Deactivated {count} employee(s) and their sub-ledgers.")
