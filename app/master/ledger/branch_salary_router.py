"""Branch-wise salary ledger endpoints, mounted on the ledger router
(/api/v1/account-master/ledger/branch-salary/...). Auth comes from the ledger router's include
in app/main.py, and each route also requires the current user like its siblings."""
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.auth.schemas import TokenPayload
from app.database import get_db
from app.master.ledger import branch_salary_service as service
from app.shared.schemas import ApiResponse, success_response

router = APIRouter(prefix="/branch-salary")


@router.get(
    "/branches",
    response_model=ApiResponse,
    summary="Branch Salary Ledgers - Branch List",
    description="Every iSmart branch that has salary ledger folders: X1001{bbb} (expense) and L2002{bbb} (liability).",
)
async def list_branch_salary_branches(
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.list_branches(db)
    return success_response([b.model_dump() for b in data])


@router.get(
    "/branches/{branchNo}/ledgers",
    response_model=ApiResponse,
    summary="Branch Salary Ledgers - Ledgers of a Branch",
    description=(
        "All salary ledgers of one branch (e.g. 120 = MUMBAI) with total debit, total credit, closing "
        "balance and transaction count, split into expense and liability ledgers. Optional fromDate/toDate."
    ),
)
async def get_branch_salary_ledgers(
    branchNo: str,
    fromDate: date | None = Query(None, description="Include entries on or after this date."),
    toDate: date | None = Query(None, description="Include entries on or before this date."),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_branch_ledgers(db, branch_no=branchNo, from_date=fromDate, to_date=toDate)
    return success_response(data.model_dump())


@router.get(
    "/branches/{branchNo}/header",
    response_model=ApiResponse,
    summary="Branch Salary - Branch Header",
    description="Branch name, salary ledger folders, active FY, ledger counts and opening balances for one branch.",
)
async def get_branch_salary_branch_header(
    branchNo: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_branch_header(db, branch_no=branchNo)
    return success_response(data.model_dump())


@router.get(
    "/branches/{branchNo}/entries",
    response_model=ApiResponse,
    summary="Branch Salary - Branch Entries",
    description=(
        "Every posting on all salary ledgers of one branch, oldest first, with each salary head's debit/credit "
        "pair kept together. Each row carries the head (headNo, headName), the ledger posted to, the "
        "counterparty ledger, voucher, source and amounts. Filters: fromDate, toDate, search, headNo (e.g. 001)."
    ),
)
async def get_branch_salary_branch_entries(
    branchNo: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(50, ge=1, le=500, description="Rows per page (max 500)."),
    fromDate: date | None = Query(None, description="Include entries on or after this date."),
    toDate: date | None = Query(None, description="Include entries on or before this date."),
    search: str | None = Query(None, description="Search voucher number, narration or source reference."),
    headNo: str | None = Query(None, description="Only this salary head, e.g. 001 = Basic."),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_branch_entries(
        db, branch_no=branchNo, page=page, limit=limit, from_date=fromDate, to_date=toDate,
        search=search, head_no=headNo,
    )
    return success_response(data.model_dump())


@router.get(
    "/branches/{branchNo}/footer",
    response_model=ApiResponse,
    summary="Branch Salary - Branch Footer",
    description=(
        "Totals by salary head (expense and liability side of each head) and for the whole branch: total "
        "expense, total liability, total debit = total credit. Optional fromDate/toDate."
    ),
)
async def get_branch_salary_branch_footer(
    branchNo: str,
    fromDate: date | None = Query(None, description="Include entries on or after this date."),
    toDate: date | None = Query(None, description="Include entries on or before this date."),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_branch_footer(db, branch_no=branchNo, from_date=fromDate, to_date=toDate)
    return success_response(data.model_dump())


@router.get(
    "/{gl_code}/header",
    response_model=ApiResponse,
    summary="Branch Salary Ledger Header",
    description=(
        "Header for one branch salary ledger, e.g. X1001120001 (MUMBAI - Basic Salary Expense) or "
        "L2002120025 (MUMBAI - Salary Deduction Clearing): branch, head, account type, active FY, "
        "opening balance. 422 GL_INVALID_RANGE for any code outside X1001{bbb}{nnn} / L2002{bbb}{nnn}."
    ),
)
async def get_branch_salary_header(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_header(db, gl_code=gl_code)
    return success_response(data.model_dump())


@router.get(
    "/{gl_code}/entries",
    response_model=ApiResponse,
    summary="Branch Salary Ledger Entries",
    description=(
        "Paginated postings on one branch salary ledger, oldest first: voucher (e.g. JVF/MUMBAI/1026), "
        "status, source (PAYROLL / LOCK-<lock id>), cost center, counterparty ledger (the other side of "
        "the salary head's debit/credit pair), narration, debit, credit and running balance. "
        "Filters: fromDate, toDate, search (voucher, narration, source ref)."
    ),
)
async def get_branch_salary_entries(
    gl_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(20, ge=1, le=500, description="Rows per page (max 500)."),
    fromDate: date | None = Query(None, description="Include entries on or after this date."),
    toDate: date | None = Query(None, description="Include entries on or before this date."),
    search: str | None = Query(None, description="Search voucher number, narration or source reference."),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_entries(
        db, gl_code=gl_code, page=page, limit=limit, from_date=fromDate, to_date=toDate, search=search,
    )
    return success_response(data.model_dump())


@router.get(
    "/{gl_code}/footer",
    response_model=ApiResponse,
    summary="Branch Salary Ledger Footer",
    description="Total debit, total credit, closing balance and transaction count for one branch salary ledger.",
)
async def get_branch_salary_footer(
    gl_code: str,
    fromDate: date | None = Query(None, description="Include entries on or after this date."),
    toDate: date | None = Query(None, description="Include entries on or before this date."),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_footer(db, gl_code=gl_code, from_date=fromDate, to_date=toDate)
    return success_response(data.model_dump())
