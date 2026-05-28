from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_role
from app.auth.schemas import TokenPayload
from app.database import get_db
from app.shared.schemas import ApiResponse, success_response

from app.master.accounts import service
from app.master.accounts.schemas import CreateAccountRequest

router = APIRouter()


@router.get("/summary", response_model=ApiResponse)
async def get_account_summary(
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(require_role("org:ae")),
):
    """Dashboard summary cards — counts by type and active/inactive split."""
    summary = await service.get_summary(db)
    return success_response(summary.model_dump())


@router.get("/types", response_model=ApiResponse)
async def list_account_types(
    _user: TokenPayload = Depends(require_role("org:ae")),
):
    """Supported account types: ROOT, GROUP, LEDGER (with descriptions and isPostable flag)."""
    types = service.get_account_types()
    return success_response([t.model_dump() for t in types])


@router.get("/generate-code", response_model=ApiResponse)
async def generate_next_code(
    parentCode: str = Query(..., description="Parent account gl_code (e.g., 'A', 'A1')"),
    type: str = Query(..., description="FOLDER, SUBFOLDER, SUB_SUBFOLDER or ACCOUNT", pattern="^(FOLDER|SUBFOLDER|SUB_SUBFOLDER|ACCOUNT)$"),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(require_role("org:ae")),
):
    """Preview the next GL code for a child of `parentCode`. Non-binding — final code is allocated atomically at create time."""
    preview = await service.preview_next_code(db, parent_code=parentCode, new_type=type)
    return success_response(preview.model_dump())


@router.get("", response_model=ApiResponse)
async def list_accounts(
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    search: str | None = Query(None),
    parentCode: str | None = Query(None, description="Pass empty string to get ROOT-level accounts"),
    type: str | None = Query(None, pattern="^(ROOT|FOLDER|SUBFOLDER|SUB_SUBFOLDER|ACCOUNT)$"),
    includeInactive: bool = Query(False),
    sortBy: str = Query("code", pattern="^(code|name|type|createdAt|updatedAt)$"),
    sortOrder: str = Query("asc", pattern="^(asc|desc)$"),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(require_role("org:ae")),
):
    """List/search/filter accounts. For lazy-load tree: pass `parentCode=""` for roots, then drill in by code."""
    response = await service.list_accounts(
        db,
        page=page,
        limit=limit,
        search=search,
        parent_code=parentCode,
        type_filter=type,
        include_inactive=includeInactive,
        sort_by=sortBy,
        sort_order=sortOrder,
    )
    return success_response(response.model_dump())


@router.post("", response_model=ApiResponse, status_code=201)
async def create_account(
    payload: CreateAccountRequest,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(require_role("org:ae")),
):
    """Create a GROUP or LEDGER under an existing parent. GL code is auto-generated atomically."""
    account = await service.create_account(db, payload)
    return success_response(account.model_dump())
