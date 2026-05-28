from fastapi import HTTPException, status
from sqlalchemy import select, func, text
from sqlalchemy.orm import aliased
from sqlalchemy.ext.asyncio import AsyncSession

from app.master.accounts.models import Account
from app.master.accounts.schemas import (
    AccountSummaryResponse,
    AccountListItem,
    AccountListResponse,
    AccountTypeOption,
    GenerateCodeResponse,
    CreateAccountRequest,
    AccountDetailResponse,
)

_LEVEL = {"ROOT": 0, "FOLDER": 1, "SUBFOLDER": 2, "SUB_SUBFOLDER": 3, "ACCOUNT": 4}


async def _fetch_balances(db: AsyncSession, account_ids: list[int]) -> dict[int, int]:
    """Return net balance (DR − CR from POSTED entries) for each id,
    aggregated recursively over all descendant leaf accounts."""
    if not account_ids:
        return {}
    # IDs come from the DB query above — safe to interpolate as integers.
    id_list = ", ".join(str(i) for i in account_ids)
    sql = text(f"""
        WITH RECURSIVE descendants AS (
            SELECT id, id AS root_id
            FROM account_master.accounts
            WHERE id IN ({id_list})
            UNION ALL
            SELECT a.id, d.root_id
            FROM account_master.accounts a
            JOIN descendants d ON a.parent_id = d.id
        ),
        leaf_balances AS (
            SELECT jel.account_id,
                SUM(CASE WHEN jel.entry_type = 'DR' THEN jel.amount
                         ELSE -jel.amount END) AS net
            FROM account_master.journal_entry_lines jel
            JOIN account_master.journal_entries je ON je.id = jel.journal_entry_id
            WHERE je.status = 'POSTED'
            GROUP BY jel.account_id
        )
        SELECT d.root_id, COALESCE(SUM(lb.net), 0) AS balance
        FROM descendants d
        LEFT JOIN leaf_balances lb ON lb.account_id = d.id
        GROUP BY d.root_id
    """)
    rows = (await db.execute(sql)).all()
    return {row[0]: int(row[1]) for row in rows}


def _suffix_len(parent_type: str) -> int:
    return 1 if parent_type == "ROOT" else 3


def _propose_code(parent_gl_code: str, parent_type: str, sibling_gl_codes: list[str]) -> tuple[str, int]:
    slen = _suffix_len(parent_type)
    max_num = 0
    for code in sibling_gl_codes:
        if code.startswith(parent_gl_code):
            suffix = code[len(parent_gl_code):]
            if suffix.isdigit():
                max_num = max(max_num, int(suffix))
    proposed = f"{parent_gl_code}{max_num + 1:0{slen}d}"
    return proposed, slen


# ──────────────────────────────────────────────────────────────────────────────
# EP1 — Summary
# ──────────────────────────────────────────────────────────────────────────────
async def get_summary(db: AsyncSession) -> AccountSummaryResponse:
    rows = (
        await db.execute(
            select(Account.account_type, Account.is_active, func.count())
            .group_by(Account.account_type, Account.is_active)
        )
    ).all()

    counts: dict[str, int] = {t: 0 for t in _LEVEL}
    active = inactive = 0
    for t, is_active, n in rows:
        counts[t] = counts.get(t, 0) + n
        if is_active:
            active += n
        else:
            inactive += n

    return AccountSummaryResponse(
        totalAccounts=active + inactive,
        rootAccounts=counts["ROOT"],
        folderAccounts=counts["FOLDER"],
        subfolderAccounts=counts["SUBFOLDER"],
        subSubfolderAccounts=counts["SUB_SUBFOLDER"],
        leafAccounts=counts["ACCOUNT"],
        activeAccounts=active,
        inactiveAccounts=inactive,
        totalEntries = 0
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP2 — List
# ──────────────────────────────────────────────────────────────────────────────
async def list_accounts(
    db: AsyncSession,
    *,
    page: int,
    limit: int,
    search: str | None,
    parent_code: str | None,
    type_filter: str | None,
    include_inactive: bool,
    sort_by: str,
    sort_order: str,
) -> AccountListResponse:
    if page < 1:
        page = 1
    if limit < 1 or limit > 200:
        limit = 50

    Parent = aliased(Account)
    base_q = select(Account, Parent.gl_code.label("parent_gl_code")).outerjoin(
        Parent, Account.parent_id == Parent.id
    )

    if not include_inactive:
        base_q = base_q.where(Account.is_active.is_(True))

    if parent_code is not None:
        if parent_code == "":
            base_q = base_q.where(Account.parent_id.is_(None))
        else:
            parent_row = (
                await db.execute(select(Account).where(Account.gl_code == parent_code))
            ).scalar_one_or_none()
            if parent_row is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail={"message": "Parent account not found", "parentCode": parent_code},
                )
            base_q = base_q.where(Account.parent_id == parent_row.id)

    if type_filter:
        base_q = base_q.where(Account.account_type == type_filter)

    if search:
        like = f"%{search}%"
        base_q = base_q.where(
            Account.gl_code.ilike(like) | Account.name.ilike(like)
        )

    sort_col_map = {
        "code": Account.gl_code,
        "name": Account.name,
        "type": Account.account_type,
        "createdAt": Account.created_at,
        "updatedAt": Account.updated_at,
    }
    sort_col = sort_col_map.get(sort_by, Account.gl_code)
    if sort_order.lower() == "desc":
        base_q = base_q.order_by(sort_col.desc())
    else:
        base_q = base_q.order_by(sort_col.asc())

    total = (
        await db.scalar(select(func.count()).select_from(base_q.subquery()))
    ) or 0

    offset = (page - 1) * limit
    rows = (await db.execute(base_q.offset(offset).limit(limit))).all()

    page_ids = [r.Account.id for r in rows]
    children_set: set[int] = set()
    if page_ids:
        child_rows = (
            await db.execute(
                select(Account.parent_id)
                .where(Account.parent_id.in_(page_ids))
                .distinct()
            )
        ).all()
        children_set = {row[0] for row in child_rows if row[0] is not None}

    balances = await _fetch_balances(db, page_ids)

    items = [
        AccountListItem(
            id=r.Account.id,
            code=r.Account.gl_code,
            name=r.Account.name,
            type=r.Account.account_type,
            parentCode=r.parent_gl_code,
            nature=r.Account.nature,
            isLeaf=r.Account.is_leaf,
            isActive=r.Account.is_active,
            hasChildren=r.Account.id in children_set,
            balance=balances.get(r.Account.id, 0),
            createdAt=r.Account.created_at,
            updatedAt=r.Account.updated_at,
        )
        for r in rows
    ]

    total_pages = (total + limit - 1) // limit if total else 1
    return AccountListResponse(
        items=items,
        currentPage=page,
        totalPages=total_pages,
        totalItems=total,
        limit=limit,
        hasNextPage=page < total_pages,
        hasPreviousPage=page > 1,
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP3 — Types
# ──────────────────────────────────────────────────────────────────────────────
def get_account_types() -> list[AccountTypeOption]:
    return [
        AccountTypeOption(
            value="ROOT",
            label="Root",
            description="Top-level category (Asset, Liability, Equity, Revenue, Expense). Seeded; not creatable via API.",
            isPostable=False,
        ),
        AccountTypeOption(
            value="FOLDER",
            label="Folder",
            description="First-level grouping under a ROOT. Cannot receive voucher postings.",
            isPostable=False,
        ),
        AccountTypeOption(
            value="SUBFOLDER",
            label="Sub-folder",
            description="Second-level grouping under a FOLDER. Cannot receive voucher postings.",
            isPostable=False,
        ),
        AccountTypeOption(
            value="SUB_SUBFOLDER",
            label="Sub-sub-folder",
            description="Third-level grouping under a SUBFOLDER. Cannot receive voucher postings.",
            isPostable=False,
        ),
        AccountTypeOption(
            value="ACCOUNT",
            label="Account (Leaf)",
            description="Leaf account where vouchers are posted. Has a balance and DR/CR movement.",
            isPostable=True,
        ),
    ]


# ──────────────────────────────────────────────────────────────────────────────
# EP4 — Generate code (preview, non-binding)
# ──────────────────────────────────────────────────────────────────────────────
async def preview_next_code(
    db: AsyncSession, *, parent_code: str, new_type: str
) -> GenerateCodeResponse:
    parent = (
        await db.execute(select(Account).where(Account.gl_code == parent_code))
    ).scalar_one_or_none()
    if parent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"message": "Parent account not found", "parentCode": parent_code},
        )
    if parent.account_type == "ACCOUNT":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": "Leaf accounts (ACCOUNT) cannot have children", "parentCode": parent_code},
        )
    if _LEVEL.get(new_type, -1) <= _LEVEL[parent.account_type]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "message": "Child type must be deeper in the hierarchy than the parent",
                "parentType": parent.account_type,
                "requestedType": new_type,
            },
        )

    sibling_codes = [
        row[0]
        for row in (
            await db.execute(
                select(Account.gl_code).where(Account.parent_id == parent.id)
            )
        ).all()
    ]
    proposed, slen = _propose_code(parent.gl_code, parent.account_type, sibling_codes)

    return GenerateCodeResponse(
        proposedCode=proposed,
        parentCode=parent_code,
        type=new_type,
        suffixLength=slen,
        message="Preview only — final code is allocated at create time.",
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP5 — Create
# ──────────────────────────────────────────────────────────────────────────────
async def create_account(
    db: AsyncSession, payload: CreateAccountRequest
) -> AccountDetailResponse:
    parent = (
        await db.execute(select(Account).where(Account.gl_code == payload.parentCode))
    ).scalar_one_or_none()
    if parent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"message": "Parent account not found", "parentCode": payload.parentCode},
        )
    if parent.account_type == "ACCOUNT":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": "Leaf accounts (ACCOUNT) cannot have children", "parentCode": payload.parentCode},
        )
    if _LEVEL.get(payload.type, -1) <= _LEVEL[parent.account_type]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "message": "Child type must be deeper in the hierarchy than the parent",
                "parentType": parent.account_type,
                "requestedType": payload.type,
            },
        )
    if not parent.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"message": "Parent account is inactive", "parentCode": payload.parentCode},
        )

    # Name uniqueness within siblings
    sibling = (
        await db.execute(
            select(Account).where(
                Account.parent_id == parent.id,
                func.lower(Account.name) == payload.name.strip().lower(),
            )
        )
    ).scalar_one_or_none()
    if sibling is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "An account with this name already exists under the same parent",
                "parentCode": payload.parentCode,
                "existingCode": sibling.gl_code,
            },
        )

    sibling_codes = [
        row[0]
        for row in (
            await db.execute(
                select(Account.gl_code).where(Account.parent_id == parent.id)
            )
        ).all()
    ]
    new_code, _ = _propose_code(parent.gl_code, parent.account_type, sibling_codes)

    account = Account(
        gl_code=new_code,
        name=payload.name.strip(),
        account_type=payload.type,
        nature=parent.nature,
        parent_id=parent.id,
        is_leaf=(payload.type == "ACCOUNT"),
        is_active=True,
    )
    db.add(account)
    await db.commit()
    await db.refresh(account)

    return AccountDetailResponse(
        id=account.id,
        code=account.gl_code,
        name=account.name,
        type=account.account_type,
        parentCode=parent.gl_code,
        nature=account.nature,
        isLeaf=account.is_leaf,
        isActive=account.is_active,
        createdAt=account.created_at,
        updatedAt=account.updated_at,
    )
