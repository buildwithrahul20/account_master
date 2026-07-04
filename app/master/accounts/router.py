from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.auth.schemas import TokenPayload
from app.database import get_db
from app.shared.schemas import ApiResponse, success_response

from app.master.accounts import service
from app.master.accounts.schemas import CreateAccountRequest, UpdateAccountRequest

router = APIRouter()


@router.get("/summary", response_model=ApiResponse)
async def get_account_summary(
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    """Dashboard summary cards — counts by type and active/inactive split."""
    summary = await service.get_summary(db)
    return success_response(summary.model_dump())


@router.get("/types", response_model=ApiResponse)
async def list_account_types(
    _user: TokenPayload = Depends(get_current_user),
):
    """Supported account types: ROOT, GROUP, LEDGER (with descriptions and isPostable flag)."""
    types = service.get_account_types()
    return success_response([t.model_dump() for t in types])


@router.get("/generate-code", response_model=ApiResponse)
async def generate_next_code(
    parentCode: str = Query(..., description="Parent account gl_code (e.g., 'A', 'A1')"),
    type: str = Query(..., description="FOLDER, SUBFOLDER, SUB_SUBFOLDER or ACCOUNT", pattern="^(FOLDER|SUBFOLDER|SUB_SUBFOLDER|ACCOUNT)$"),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    """Preview the next GL code for a child of `parentCode`. Non-binding — final code is allocated atomically at create time."""
    preview = await service.preview_next_code(db, parent_code=parentCode, new_type=type)
    return success_response(preview.model_dump())


@router.get("", response_model=ApiResponse)
async def list_accounts(
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    targetType: str | None = Query(
        None,
        description="When set, returns eligible parent accounts for the given target type",
        pattern="^(FOLDER|SUBFOLDER|SUB_SUBFOLDER|ACCOUNT)$",
    ),
    isPostable: bool | None = Query(
        None,
        description="Filter by postability (true=ACCOUNT leaves only, false=non-leaf only). Only used with targetType.",
    ),
    search: str | None = Query(None),
    parentCode: str | None = Query(None, description="Pass empty string to get ROOT-level accounts"),
    type: str | None = Query(None, pattern="^(ROOT|FOLDER|SUBFOLDER|SUB_SUBFOLDER|ACCOUNT)$"),
    includeInactive: bool = Query(False),
    sortBy: str = Query("code", pattern="^(code|name|type|createdAt|updatedAt)$"),
    sortOrder: str = Query("asc", pattern="^(asc|desc)$"),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    
    print("list account::", targetType, isPostable, search, parentCode, type, includeInactive, sortBy, sortOrder)
    """List/search/filter accounts.

    - With `targetType`: returns eligible parent accounts for creating a new account of that type.
    - Without `targetType`: standard paginated list with search/filter/sort.
      For lazy-load tree pass `parentCode=""` for roots, then drill in by code.
    """
    # print("list account::", targetType, isPostable, search, parentCode, type, includeInactive, sortBy, sortOrder)
    if targetType is not None:
        response = await service.list_eligible_parents(
            db,
            target_type=targetType,
            is_postable=isPostable,
            page=page,
            limit=limit,
        )
        return success_response(response.model_dump())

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
    _user: TokenPayload = Depends(get_current_user),
):
    """Create a GROUP or LEDGER under an existing parent. GL code is auto-generated atomically."""
    account = await service.create_account(db, payload)
    return success_response(account.model_dump())


@router.put("/{account_id}", response_model=ApiResponse)
async def update_account(
    account_id: int,
    payload: UpdateAccountRequest,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    """Rename an account and/or move it to a new parent.

    GL code and account type are immutable. Circular parent assignments,
    hierarchy violations, and duplicate sibling names are rejected.
    """
    account = await service.update_account(db, account_id, payload)
    return success_response(account.model_dump())


@router.delete("/{account_id}", response_model=ApiResponse)
async def delete_account(
    account_id: int,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    """Delete an account and all its descendants.

    Blocked if the account or any descendant has posted journal entries.
    ROOT accounts cannot be deleted. Retired GL codes are never reused.
    """
    result = await service.delete_account(db, account_id)
    return success_response(result.model_dump())
