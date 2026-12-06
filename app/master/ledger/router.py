from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.auth.schemas import TokenPayload
from app.database import get_db
from app.shared.schemas import ApiResponse, success_response

from app.master.ledger import service

router = APIRouter()


@router.get(
    "/fixed-assets/entries/{entry_id}/details",
    response_model=ApiResponse,
    summary="Fixed Asset Entry Details",
    description=(
        "Returns full metadata for a single fixed-asset entry identified by its UUID. "
        "Returns 404 ENTRY_NOT_FOUND for malformed or unknown IDs."
    ),
)
async def get_fixed_asset_details(
    entry_id: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_fixed_asset_details(db, entry_id=entry_id)
    return success_response(data.model_dump())


@router.get(
    "/fixed-assets/{gl_code}/summary",
    response_model=ApiResponse,
    summary="Fixed Asset Ledger Summary",
    description=(
        "Returns header card details and footer financial totals for a single "
        "fixed-asset GL account. **glCode must be within the A1XXX range and must "
        "be a postable (leaf) account.** Folder codes such as `A1` are rejected "
        "explicitly with a descriptive error."
    ),
)
async def get_fixed_asset_summary(
    gl_code: str,
    asOfDate: date | None = Query(
        None,
        description="Point-in-time date for audit reporting. Defaults to today.",
    ),
    includeDisposed: bool = Query(
        False,
        description=(
            "When true, disposed assets whose purchase_date <= asOfDate are "
            "included in all totals (historical NBV view). "
            "When false (default), only assets still active on asOfDate are counted."
        ),
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_fixed_asset_summary(
        db,
        gl_code=gl_code,
        as_of_date=asOfDate,
        include_disposed=includeDisposed,
    )
    return success_response(data.model_dump())


@router.get(
    "/fixed-assets/{gl_code}/entries",
    response_model=ApiResponse,
    summary="Fixed Asset Ledger Data Grid",
    description=(
        "Returns a paginated list of fixed-asset entries for a single GL account. "
        "Supports date range, status, tag filtering, and column-level sorting."
    ),
)
async def get_fixed_asset_entries(
    gl_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(50, ge=1, le=200, description="Rows per page (max 200)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this voucher date."),
    toDate: date | None = Query(None, description="Filter entries on or before this voucher date."),
    asOfDate: date | None = Query(None, description="Exclude assets created after this date."),
    entryType: str | None = Query(
        None,
        description="Filter by voucher type (PURCHASE_VOUCHER, JOURNAL_VOUCHER, etc.).",
    ),
    assetStatus: str | None = Query(
        None,
        description="Filter by asset status: ACTIVE | DISPOSED | SOLD | SCRAPPED.",
    ),
    assetTag: str | None = Query(None, description="Partial match on asset tag (case-insensitive)."),
    sortBy: Literal["date", "purchaseValue", "netBookValue", "assetTag"] = Query(
        "date", description="Column to sort by."
    ),
    sortOrder: Literal["asc", "desc"] = Query("desc", description="Sort direction."),
    includeReversed: bool = Query(False, description="When true, reversed entries are included."),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_fixed_asset_entries(
        db,
        gl_code=gl_code,
        page=page,
        limit=limit,
        from_date=fromDate,
        to_date=toDate,
        as_of_date=asOfDate,
        entry_type=entryType,
        asset_status=assetStatus,
        asset_tag=assetTag,
        sort_by=sortBy,
        sort_order=sortOrder,
        include_reversed=includeReversed,
    )
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Employee Advance Ledger
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/employee-advances",
    response_model=ApiResponse,
    summary="Employee Advance Ledger List",
    description=(
        "Returns a paginated list of employee advance sub-ledgers with their "
        "closing balance, for browsing/searching before drilling into a single "
        "employee's header/entries/footer via glCode."
    ),
)
async def list_employee_advances(
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    search: str | None = Query(None, description="Search by employee name, code, or GL code."),
    department: str | None = Query(None),
    includeInactive: bool = Query(False),
    sortBy: Literal["employeeName", "glCode", "balance"] = Query("employeeName"),
    sortOrder: Literal["asc", "desc"] = Query("asc"),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.list_employee_advances(
        db,
        page=page,
        limit=limit,
        search=search,
        department=department,
        include_inactive=includeInactive,
        sort_by=sortBy,
        sort_order=sortOrder,
    )
    return success_response(data.model_dump())


@router.get(
    "/employee-advances/{gl_code}/validate-settlement",
    response_model=ApiResponse,
    summary="Pre-check: Settlement Credit vs Outstanding Balance",
    description=(
        "Validates that a proposed settlement credit does not exceed the employee's "
        "outstanding advance (DR) balance. Returns 400 OVER_SETTLEMENT if it does. "
        "Call this before posting a settlement voucher to fast-fail on the client."
    ),
)
async def validate_settlement(
    gl_code: str,
    creditAmount: Decimal = Query(..., gt=0, description="Proposed credit amount to validate."),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    await service.validate_settlement_credit(db, gl_code=gl_code, proposed_credit=creditAmount)
    return success_response({"valid": True, "message": "Settlement amount is within the outstanding advance balance."})


@router.get(
    "/employee-advances/{gl_code}/header",
    response_model=ApiResponse,
    summary="Employee Advance Ledger Header",
    description=(
        "Resolves the employee sub-ledger GL code (e.g. A3001001001-EMP-001) and "
        "returns the employee identity, active financial year, and opening balance."
    ),
)
async def get_employee_advance_header(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_employee_advance_header(db, gl_code=gl_code)
    return success_response(data.model_dump())


@router.get(
    "/employee-advances/{gl_code}/entries",
    response_model=ApiResponse,
    summary="Employee Advance Ledger Entries",
    description=(
        "Returns a paginated transaction grid for an employee advance sub-ledger. "
        "Supports date range, entry type (Payment/Receipt), and status filters."
    ),
)
async def get_employee_advance_entries(
    gl_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(50, ge=1, le=200, description="Rows per page (max 200)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this date."),
    toDate: date | None = Query(None, description="Filter entries on or before this date."),
    entryType: str | None = Query(
        None, description="Filter by entry type: Payment or Receipt."
    ),
    status: str | None = Query(
        None, description="Filter by journal entry status: DRAFT | SUBMITTED | APPROVED | POSTED."
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_employee_advance_entries(
        db,
        gl_code=gl_code,
        page=page,
        limit=limit,
        from_date=fromDate,
        to_date=toDate,
        entry_type=entryType,
        status_filter=status,
    )
    return success_response(data.model_dump())


@router.get(
    "/employee-advances/{gl_code}/footer",
    response_model=ApiResponse,
    summary="Employee Advance Ledger Footer",
    description=(
        "Returns aggregated totals (total debit, total credit, closing balance) "
        "for an employee advance sub-ledger, avoiding client-side reduce on paginated data."
    ),
)
async def get_employee_advance_footer(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_employee_advance_footer(db, gl_code=gl_code)
    return success_response(data.model_dump())


@router.get(
    "/expense/reliever/header",
    response_model=ApiResponse,
    summary="Reliever Expense Ledger Header",
    description=(
        "Returns header metadata for the reliever expense ledger account X2002002001. "
        "This fixed expense account is used for temporary staff replacement payments."
    ),
)
async def get_reliever_expense_header(
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_reliever_expense_header(db)
    return success_response(data.model_dump())


@router.get(
    "/expense/reliever/entries",
    response_model=ApiResponse,
    summary="Reliever Expense Ledger Entries",
    description=(
        "Returns a paginated transaction grid for the reliever expense ledger X2002002001. "
        "Supports filtering by date range and reliever metadata."
    ),
)
async def get_reliever_expense_entries(
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(50, ge=1, le=200, description="Rows per page (max 200)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this voucher date."),
    toDate: date | None = Query(None, description="Filter entries on or before this voucher date."),
    search: str | None = Query(None, description="Search by reliever name, replaced employee, voucher number, narration, site, or customer."),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_reliever_expense_entries(
        db,
        page=page,
        limit=limit,
        search=search,
        from_date=fromDate,
        to_date=toDate,
    )
    return success_response(data.model_dump())


@router.get(
    "/expense/reliever/footer",
    response_model=ApiResponse,
    summary="Reliever Expense Ledger Footer",
    description=(
        "Returns aggregated totals for the reliever expense ledger account X2002002001, "
        "including total debit, total credit, and closing balance."
    ),
)
async def get_reliever_expense_footer(
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_reliever_expense_footer(db)
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Bank Ledger
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/bank/{gl_code}/header",
    response_model=ApiResponse,
    summary="Bank Ledger Header",
    description=(
        "Returns bank master metadata (bank name, account number, IFSC, branch, account type) "
        "plus active financial year and opening balance for the given A3004XXX GL code."
    ),
)
async def get_bank_header(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_bank_header(db, gl_code=gl_code)
    return success_response(data.model_dump())


@router.get(
    "/bank/{gl_code}/entries",
    response_model=ApiResponse,
    summary="Bank Ledger Data Grid",
    description=(
        "Returns a paginated bank transaction grid with continuous running balance. "
        "Page 1 always includes a synthetic opening-balance row as the first entry. "
        "EC: fromDate > toDate → 400. Missing counterparty → 'UNCATEGORIZED_LEDGER_ERROR'."
    ),
)
async def get_bank_entries(
    gl_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(100, ge=1, le=500, description="Rows per page (max 500)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this date."),
    toDate: date | None = Query(None, description="Filter entries on or before this date."),
    status: str | None = Query(
        None, description="Filter by ledger entry status: POSTED | RECONCILED."
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_bank_entries(
        db,
        gl_code=gl_code,
        page=page,
        limit=limit,
        from_date=fromDate,
        to_date=toDate,
        status_filter=status,
    )
    return success_response(data.model_dump())


@router.get(
    "/bank/{gl_code}/footer",
    response_model=ApiResponse,
    summary="Bank Ledger Footer",
    description=(
        "Returns aggregated totals for the bank account: total debit (including opening balance), "
        "total credit, and closing balance. Avoids client-side reduce over thousands of rows."
    ),
)
async def get_bank_footer(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_bank_footer(db, gl_code=gl_code)
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# TDS Receivable Ledger (A3006XXX)
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/tds-receivable/{gl_code}/header",
    response_model=ApiResponse,
    summary="TDS Receivable Ledger Header",
    description=(
        "Returns the green title-header context for a TDS receivable GL account. "
        "Resolves account name, parent code, active financial year, and opening balance. "
        "**glCode must be a postable leaf within the A3006XXX range (e.g. A3006001). "
        "Folder code A3006 is rejected explicitly.**"
    ),
)
async def get_tds_header(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_tds_header(db, gl_code=gl_code)
    return success_response(data.model_dump())


@router.get(
    "/tds-receivable/{gl_code}/entries",
    response_model=ApiResponse,
    summary="TDS Receivable Data Grid",
    description=(
        "Returns the paginated 13-column TDS receivable grid. "
        "Client TAN/PAN/Name are bridged from the Commercial module metadata stored at "
        "posting time. Credit rows (ITR adjustments) carry null client fields. "
        "quarter filter accepts 1–4 (Indian FY: Q1=Apr-Jun, Q2=Jul-Sep, Q3=Oct-Dec, Q4=Jan-Mar)."
    ),
)
async def get_tds_entries(
    gl_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(100, ge=1, le=500, description="Rows per page (max 500)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this date."),
    toDate: date | None = Query(None, description="Filter entries on or before this date."),
    quarter: int | None = Query(
        None,
        ge=1,
        le=4,
        description="Filter by Indian FY quarter: 1=Apr-Jun, 2=Jul-Sep, 3=Oct-Dec, 4=Jan-Mar.",
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_tds_entries(
        db,
        gl_code=gl_code,
        page=page,
        limit=limit,
        from_date=fromDate,
        to_date=toDate,
        quarter=quarter,
    )
    return success_response(data.model_dump())


@router.get(
    "/tds-receivable/{gl_code}/footer",
    response_model=ApiResponse,
    summary="TDS Receivable Footer / Summary",
    description=(
        "Returns aggregated column totals for the TDS receivable grid: "
        "total gross invoice amount, total TDS debited, total credits (ITR adjustments), "
        "and closing running balance. Avoids client-side reduce over paginated rows."
    ),
)
async def get_tds_footer(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_tds_footer(db, gl_code=gl_code)
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Prepaid Ledger
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/prepaid/{gl_code}/validate-amortization",
    response_model=ApiResponse,
    summary="Pre-check: Amortization Credit vs Remaining Prepaid Balance",
    description=(
        "Validates that a proposed amortization credit does not exceed the prepaid "
        "account's remaining asset balance (Total Debit − Total Credit). "
        "Returns 400 OVER_AMORTIZATION if it does. "
        "Pass jvDate to also enforce closed-period protection: "
        "returns 400 CLOSED_ACCOUNTING_PERIOD if the date falls in a closed FY. "
        "Call this before posting an amortization JV to fast-fail on the client."
    ),
)
async def validate_prepaid_amortization(
    gl_code: str,
    creditAmount: Decimal = Query(..., gt=0, description="Proposed amortization credit amount to validate."),
    jvDate: date | None = Query(None, description="Optional JV date; triggers closed-period check."),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.validate_prepaid_amortization(
        db,
        gl_code=gl_code,
        credit_amount=creditAmount,
        jv_date=jvDate,
    )
    return success_response(data)


@router.get(
    "/prepaid/{gl_code}/entries",
    response_model=ApiResponse,
    summary="Prepaid Ledger Data Grid",
    description=(
        "Returns a paginated chronological list of Purchase vouchers and Amortization JVs "
        "for a prepaid expense GL account. No per-row running balance is returned by design "
        "(see PRD §5.3). Supports date range, voucherType (Purchase | JV), and vendor filters."
    ),
)
async def get_prepaid_entries(
    gl_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(100, ge=1, le=500, description="Rows per page (max 500)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this date."),
    toDate: date | None = Query(None, description="Filter entries on or before this date."),
    voucherType: str | None = Query(
        None,
        description="Filter by voucher type: 'Purchase' (PURCHASE_VOUCHER) or 'JV' (amortization JOURNAL_VOUCHER).",
    ),
    vendor: str | None = Query(
        None,
        description="Filter by vendor sub-ledger ID (numeric string, e.g. '42').",
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    # Validate and parse optional vendor ID
    vendor_id: int | None = None
    if vendor is not None:
        try:
            vendor_id = int(vendor)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "INVALID_VENDOR_ID",
                    "message": f"vendor must be a numeric sub-ledger ID, got '{vendor}'.",
                    "vendor": vendor,
                },
            )

    if voucherType is not None and voucherType not in ("Purchase", "JV"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_VOUCHER_TYPE",
                "message": "voucherType must be 'Purchase' or 'JV'.",
                "voucherType": voucherType,
            },
        )

    data = await service.get_prepaid_entries(
        db,
        gl_code=gl_code,
        page=page,
        limit=limit,
        from_date=fromDate,
        to_date=toDate,
        voucher_type_filter=voucherType,
        vendor_id=vendor_id,
    )
    return success_response(data.model_dump())


@router.get(
    "/prepaid/{gl_code}/footer",
    response_model=ApiResponse,
    summary="Prepaid Ledger Footer / Summary",
    description=(
        "Returns aggregated totals for a prepaid expense account without requiring "
        "client-side reduce over paginated rows: total debit (purchases), "
        "total credit (amortized to date), and remaining asset balance."
    ),
)
async def get_prepaid_footer(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_prepaid_footer(db, gl_code=gl_code)
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Sundry Debtors / Client AR Ledger (A3003XXX)
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/sundry-debtors/{client_code}/header",
    response_model=ApiResponse,
    summary="Sundry Debtor Header",
    description=(
        "Returns client identity metadata (name, GSTIN, PAN, credit limit, contact) "
        "plus opening balance and current outstanding for the given CLIENT sub-ledger code "
        "(e.g. D001). Returns 404 CLIENT_NOT_FOUND when the code does not map to any "
        "registered CLIENT sub-ledger."
    ),
)
async def get_sundry_debtor_header(
    client_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_sundry_debtor_header(db, client_code=client_code)
    return success_response(data.model_dump())


@router.get(
    "/sundry-debtors/{client_code}/entries",
    response_model=ApiResponse,
    summary="Sundry Debtor Data Grid",
    description=(
        "Returns a paginated AR tracker with the 13-column schema: date, voucher, "
        "entry type (Sales Invoice / Receipt Entry), debit, credit, running balance, "
        "narration, ref no (NEFT/UTR), cost center, site, state, approved by, "
        "and attachment bundle URL. Page 1 always prepends an Opening Balance row. "
        "EC: fromDate > toDate → 400. Missing spatial columns fall back to 'Unmapped'. "
        "EC-2: attachmentBundleUrl is null when no files are attached."
    ),
)
async def get_sundry_debtor_entries(
    client_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(100, ge=1, le=500, description="Rows per page (max 500)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this date."),
    toDate: date | None = Query(None, description="Filter entries on or before this date."),
    entryType: str | None = Query(
        None,
        description="Filter by entry type label: 'Sales Invoice' | 'Receipt Entry' | 'Journal Entry'.",
    ),
    searchTerm: str | None = Query(
        None,
        description="Wildcard search across voucher number, narration, and ref no.",
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_sundry_debtor_entries(
        db,
        client_code=client_code,
        page=page,
        limit=limit,
        from_date=fromDate,
        to_date=toDate,
        entry_type_filter=entryType,
        search_term=searchTerm,
    )
    return success_response(data.model_dump())


@router.get(
    "/sundry-debtors/{client_code}/footer",
    response_model=ApiResponse,
    summary="Sundry Debtor Footer / Summary",
    description=(
        "Returns aggregated AR totals for a client: total billed (debits including OB), "
        "total received (credits), and closing outstanding balance. "
        "Avoids client-side reduce over paginated rows."
    ),
)
async def get_sundry_debtor_footer(
    client_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_sundry_debtor_footer(db, client_code=client_code)
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# GST Input Ledger (A3007XXX) — CGST / SGST / IGST Input
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/gst-input/{gl_code}/header",
    response_model=ApiResponse,
    summary="GST Input Ledger Header",
    description=(
        "Returns the top-level GST Input account metadata, distinguishing whether the "
        "user is viewing CGST (A300701001), SGST (A300701002), or IGST (A300701003). "
        "**glCode must be a postable leaf within the A3007XXX range.** "
        "Folder code A3007 is rejected explicitly."
    ),
)
async def get_gst_input_header(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_gst_input_header(db, gl_code=gl_code)
    return success_response(data.model_dump())


@router.get(
    "/gst-input/{gl_code}/entries",
    response_model=ApiResponse,
    summary="GST Input Data Grid",
    description=(
        "Returns the paginated 15-column GST Input tax tracking matrix. "
        "The four spatial columns (costCenter, customer, site, state) are sourced from "
        "the Commercial module; they fall back to 'Unmapped' when the Commercial bridge "
        "is offline. refNo is optional and may be null. "
        "searchTerm scans voucher number and counterparty. "
        "status filter: 'Posted' | 'Draft' | 'All'."
    ),
)
async def get_gst_input_entries(
    gl_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(100, ge=1, le=500, description="Rows per page (max 500)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this date (YYYY-MM-DD)."),
    toDate: date | None = Query(None, description="Filter entries on or before this date (YYYY-MM-DD)."),
    status: str | None = Query(
        None,
        description="Filter by approval state: 'Posted' | 'Draft' | 'All'. Defaults to All.",
    ),
    searchTerm: str | None = Query(
        None,
        description="Wildcard search across voucher number and counterparty name.",
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_gst_input_entries(
        db,
        gl_code=gl_code,
        page=page,
        limit=limit,
        from_date=fromDate,
        to_date=toDate,
        status_filter=status,
        search_term=searchTerm,
    )
    return success_response(data.model_dump())


@router.get(
    "/gst-input/{gl_code}/footer",
    response_model=ApiResponse,
    summary="GST Input Footer / Summary",
    description=(
        "Returns the mathematical rollups for GST tax offsetting: total debit (tax credit "
        "earned on purchases), total credit, and closing total tax asset balance. "
        "Avoids client-side reduce over the full entries grid."
    ),
)
async def get_gst_input_footer(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_gst_input_footer(db, gl_code=gl_code)
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Conveyance Payable Ledger (L2001001)
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/conveyance-payable/{gl_code}/header",
    response_model=ApiResponse,
    summary="Conveyance Payable Ledger Header",
    description=(
        "Returns top-level liability metadata for a conveyance payable GL account "
        "(e.g. L2001001): account name, parent code, active financial year, and opening balance. "
        "**glCode must be a postable leaf LIABILITY account.** "
        "Folder-level codes are rejected with GL_NOT_POSTABLE. "
        "Non-liability accounts are rejected with GL_NOT_LIABILITY."
    ),
)
async def get_conveyance_header(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_conveyance_header(db, gl_code=gl_code)
    return success_response(data.model_dump())


@router.get(
    "/conveyance-payable/{gl_code}/entries",
    response_model=ApiResponse,
    summary="Conveyance Payable Data Grid",
    description=(
        "Returns the paginated 17-column conveyance payable liability tracking matrix. "
        "Expense entries (CR) record approved travel claims; Payment entries (DR) record actual disbursements. "
        "claimId maps to the originating conveyance request ID (source_ref_no); '-' for Payment rows. "
        "period is formatted as 'May-24' (month the travel occurred). "
        "EC-1: attachmentBundleUrl is always null for Payment rows since bank payouts carry no expense receipts. "
        "status filter: 'Posted' (approved claims) | 'Paid' (disbursed) | 'All'."
    ),
)
async def get_conveyance_entries(
    gl_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(100, ge=1, le=500, description="Rows per page (max 500)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this date."),
    toDate: date | None = Query(None, description="Filter entries on or before this date."),
    entryType: str | None = Query(
        None,
        description="Filter by entry type: 'expense' | 'payment' | 'All'.",
    ),
    status: str | None = Query(
        None,
        description="Filter by status: 'Posted' (approved claims) | 'Paid' (disbursed) | 'All'.",
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    if entryType is not None and entryType.lower() not in ("expense", "payment", "all"):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "INVALID_ENTRY_TYPE",
                "message": "entryType must be 'expense', 'payment', or 'All'.",
                "entryType": entryType,
            },
        )
    data = await service.get_conveyance_entries(
        db,
        gl_code=gl_code,
        page=page,
        limit=limit,
        from_date=fromDate,
        to_date=toDate,
        entry_type_filter=entryType,
        status_filter=status,
    )
    return success_response(data.model_dump())


@router.get(
    "/conveyance-payable/{gl_code}/footer",
    response_model=ApiResponse,
    summary="Conveyance Payable Footer / Summary",
    description=(
        "Returns the macro rollups for the conveyance payable ledger: "
        "total payments made (sum of DR entries), total claims approved (sum of CR entries), "
        "total visit count (number of expense/CR entries), and closing outstanding liability. "
        "Avoids client-side reduce over paginated rows."
    ),
)
async def get_conveyance_footer(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_conveyance_footer(db, gl_code=gl_code)
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Salary & Compliance Liability Ledger (L2002001–L2002009)
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/salary-liability/{gl_code}/header",
    response_model=ApiResponse,
    summary="Salary & Compliance Liability Header",
    description=(
        "Returns top-level liability metadata for any of the 9 salary/statutory GL accounts "
        "(L2002001 = Salary Payable, L2002002 = PF Employer, L2002003 = ESIC Employer, "
        "L2002004 = LWF Employer, L2002005 = Leave Encashment, L2002006 = PF Employee, "
        "L2002007 = ESIC Employee, L2002008 = LWF Employee, L2002009 = PT Employee). "
        "**glCode must be a postable leaf within L2002001–L2002009.** "
        "Codes outside this range are rejected with GL_INVALID_RANGE."
    ),
)
async def get_salary_liability_header(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_salary_liability_header(db, gl_code=gl_code)
    return success_response(data.model_dump())


@router.get(
    "/salary-liability/{gl_code}/entries",
    response_model=ApiResponse,
    summary="Salary & Compliance Liability Data Grid",
    description=(
        "Returns the paginated 17-column salary/statutory liability tracking matrix. "
        "JV entries (CR) record payroll bookings that increase the liability. "
        "Payment entries (DR) record bank payouts that reduce the liability. "
        "batchSearch filters by batch/payroll-run identifier (partial match). "
        "referenceDoc is always null for Payment rows — the frontend must hide the attachment "
        "icon when null (spec §11.5). Hard page limit of 100 rows enforced to safely handle "
        "massive payroll batch payloads."
    ),
)
async def get_salary_liability_entries(
    gl_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(100, ge=1, le=100, description="Rows per page (hard max 100 per spec §11.5)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this date (YYYY-MM-DD)."),
    toDate: date | None = Query(None, description="Filter entries on or before this date (YYYY-MM-DD)."),
    batchSearch: str | None = Query(None, description="Partial match on batch/payroll-run ID (e.g. 'BATCH-991')."),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_salary_liability_entries(
        db,
        gl_code=gl_code,
        page=page,
        limit=limit,
        from_date=fromDate,
        to_date=toDate,
        batch_search=batchSearch,
    )
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# TDS Payable Ledger (L2003XXX)
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/tds-payable/{gl_code}/header",
    response_model=ApiResponse,
    summary="TDS Payable Ledger Header",
    description=(
        "Returns company-level TDS context: company name, TAN number, active financial year, "
        "and current Indian FY quarter. "
        "**glCode must be a postable leaf within the L2003XXX range (e.g. L2003001). "
        "Folder code L2003 is rejected explicitly.**"
    ),
)
async def get_tds_payable_header(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_tds_payable_header(db, gl_code=gl_code)
    return success_response(data.model_dump())


@router.get(
    "/tds-payable/{gl_code}/entries",
    response_model=ApiResponse,
    summary="TDS Payable Data Grid",
    description=(
        "Returns the paginated 23-column TDS payable tax matrix. "
        "tdsCredit (Green) rows record vendor invoices where TDS was held back. "
        "tdsDebit (Red) rows record challan payments made to the government. "
        "search scans across vendor name, invoice number, and voucher number."
    ),
)
async def get_tds_payable_entries(
    gl_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(100, ge=1, le=500, description="Rows per page (max 500)."),
    search: str | None = Query(
        None, description="Freeform scan across vendor name, invoice number, and voucher number."
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_tds_payable_entries(
        db,
        gl_code=gl_code,
        page=page,
        limit=limit,
        search=search,
    )
    return success_response(data.model_dump())


@router.get(
    "/tds-payable/{gl_code}/footer",
    response_model=ApiResponse,
    summary="TDS Payable Footer / Summary",
    description=(
        "Returns macro rollups for TDS payable: total TDS deducted from vendors (CR entries), "
        "total challan payments made to government (DR entries), outstanding TDS liability, "
        "section-wise breakdown (194J / 194C), most common section, average TDS per transaction. "
        "Avoids client-side reduce over paginated rows."
    ),
)
async def get_tds_payable_footer(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_tds_payable_footer(db, gl_code=gl_code)
    return success_response(data.model_dump())


@router.get(
    "/salary-liability/{gl_code}/footer",
    response_model=ApiResponse,
    summary="Salary & Compliance Liability Footer",
    description=(
        "Returns macro rollups for a salary/statutory liability account without requiring "
        "client-side reduce over thousands of payroll rows: "
        "totalPayable (sum of all JV credits = total liability booked), "
        "pendingPayments (totalPayable minus bank payouts = outstanding liability), "
        "closingBalance (same as pendingPayments), and totalTransactions count."
    ),
)
async def get_salary_liability_footer(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_salary_liability_footer(db, gl_code=gl_code)
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Employee Reliever Account Ledger (L2001002)
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/employee-reliever/{gl_code}/header",
    response_model=ApiResponse,
    summary="Employee Reliever Account Ledger Header",
    description=(
        "Returns top-level liability metadata for an employee reliever GL account "
        "(e.g. L2001002): account name, parent code, active financial year, and opening balance. "
        "**glCode must be a postable leaf LIABILITY account.** "
        "Folder-level codes are rejected with GL_NOT_POSTABLE. "
        "Non-liability accounts are rejected with GL_NOT_LIABILITY."
    ),
)
async def get_employee_reliever_header(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_employee_reliever_header(db, gl_code=gl_code)
    return success_response(data.model_dump())


@router.get(
    "/employee-reliever/{gl_code}/entries",
    response_model=ApiResponse,
    summary="Employee Reliever Account Data Grid",
    description=(
        "Returns the paginated 17-column employee reliever liability tracking matrix. "
        "Expense entries (CR) record approved reliever claims; Payment entries (DR) record actual disbursements. "
        "claimId maps to the originating relief claim ID (source_ref_no); '-' for Payment rows. "
        "period is formatted as 'Jun-24' (month the relieving duties occurred). "
        "EC-1: attachmentBundleUrl is always null for Payment rows. "
        "status filter: 'Posted' (approved claims) | 'Paid' (disbursed) | 'All'."
    ),
)
async def get_employee_reliever_entries(
    gl_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(100, ge=1, le=500, description="Rows per page (max 500)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this date."),
    toDate: date | None = Query(None, description="Filter entries on or before this date."),
    entryType: str | None = Query(
        None,
        description="Filter by entry type: 'expense' | 'payment' | 'All'.",
    ),
    status: str | None = Query(
        None,
        description="Filter by status: 'Posted' (approved claims) | 'Paid' (disbursed) | 'All'.",
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    if entryType is not None and entryType.lower() not in ("expense", "payment", "all"):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "INVALID_ENTRY_TYPE",
                "message": "entryType must be 'expense', 'payment', or 'All'.",
                "entryType": entryType,
            },
        )
    data = await service.get_employee_reliever_entries(
        db,
        gl_code=gl_code,
        page=page,
        limit=limit,
        from_date=fromDate,
        to_date=toDate,
        entry_type_filter=entryType,
        status_filter=status,
    )
    return success_response(data.model_dump())


@router.get(
    "/employee-reliever/{gl_code}/footer",
    response_model=ApiResponse,
    summary="Employee Reliever Account Footer / Summary",
    description=(
        "Returns the macro rollups for the employee reliever ledger: "
        "total payments made (sum of DR entries), total claims approved (sum of CR entries), "
        "and closing outstanding liability. "
        "Avoids client-side reduce over paginated rows."
    ),
)
async def get_employee_reliever_footer(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_employee_reliever_footer(db, gl_code=gl_code)
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Vendor Ledger (L2005) — Unified Vendor / Sundry Creditors
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/vendor/{vendorCode}/header",
    response_model=ApiResponse,
    summary="Unified Vendor Ledger Header",
    description=(
        "Returns vendor identity (name, GSTIN, PAN, TDS section, payment terms), "
        "opening balance, current outstanding, and summary totals for a L2005 vendor. "
        "vendorCode must be a VENDOR sub-ledger GL code (e.g. L2005_001). "
        "Returns 404 VENDOR_NOT_FOUND when the code does not map to any registered vendor."
    ),
)
async def get_vendor_header(
    vendorCode: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_vendor_header(db, vendor_code=vendorCode)
    return success_response(data.model_dump())


@router.get(
    "/vendor/{vendorCode}/entries",
    response_model=ApiResponse,
    summary="Unified Vendor Ledger Data Grid",
    description=(
        "Returns the paginated 16-column vendor matrix showing all invoices (CR) and "
        "payments (DR) for a vendor. "
        "entryType filter: 'Invoice' | 'Payment'. "
        "category filter: 'HK Materials' | 'Fixed Assets' | 'Uniforms' | 'Rent' — "
        "automatically restricts to invoice rows and matches by counterparty GL code prefix. "
        "search scans voucher number, narration, and invoice reference."
    ),
)
async def get_vendor_entries(
    vendorCode: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(100, ge=1, le=500, description="Rows per page (max 500)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this date."),
    toDate: date | None = Query(None, description="Filter entries on or before this date."),
    search: str | None = Query(
        None, description="Wildcard search across voucher number, narration, and invoice ref."
    ),
    entryType: str | None = Query(
        None, description="Filter by entry type: 'Invoice' | 'Payment'."
    ),
    statusFilter: str | None = Query(
        None,
        alias="status",
        description="Filter by journal status: POSTED | APPROVED | SUBMITTED | DRAFT.",
    ),
    category: str | None = Query(
        None,
        description=(
            "Filter by expense category (Invoice rows only): "
            "'HK Materials' | 'Fixed Assets' | 'Uniforms' | 'Rent'."
        ),
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    if entryType is not None and entryType.lower() not in ("invoice", "payment"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_ENTRY_TYPE",
                "message": "entryType must be 'Invoice' or 'Payment'.",
                "entryType": entryType,
            },
        )

    valid_categories = ("HK Materials", "Fixed Assets", "Uniforms", "Rent")
    if category is not None and category not in valid_categories:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_CATEGORY",
                "message": f"category must be one of: {', '.join(valid_categories)}.",
                "category": category,
            },
        )

    data = await service.get_vendor_entries(
        db,
        vendor_code=vendorCode,
        page=page,
        limit=limit,
        from_date=fromDate,
        to_date=toDate,
        search=search,
        entry_type=entryType,
        status_filter=statusFilter,
        category=category,
    )
    return success_response(data.model_dump())


@router.get(
    "/vendor/{vendorCode}/footer",
    response_model=ApiResponse,
    summary="Unified Vendor Ledger Footer / Summary",
    description=(
        "Returns aggregated totals and category breakdown for a vendor: "
        "totalDebit (payments), totalCredit (invoices), closingBalance, and "
        "transactionCategoryBreakdown split by HK Materials / Fixed Assets / Uniforms / Rent. "
        "All category sums are derived from counterparty GL code prefixes — "
        "no client-side loop-math required."
    ),
)
async def get_vendor_footer(
    vendorCode: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_vendor_footer(db, vendor_code=vendorCode)
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Statutory GST Payable Ledger (L3000 Series) — EP 14.2 / 14.3 / 14.4
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/statutory-liability/{glCode}/header",
    response_model=ApiResponse,
    summary="Statutory GST Payable Header",
    description=(
        "Returns GST metadata for a statutory liability account. "
        "**glCode must be L3001 (CGST), L3002 (SGST), or L3003 (IGST).** "
        "Returns the ledger name, GST type, fixed rate, opening balance, "
        "and current outstanding liability balance."
    ),
)
async def get_statutory_gst_header(
    glCode: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_statutory_gst_header(db, gl_code=glCode)
    return success_response(data.model_dump())


@router.get(
    "/statutory-liability/{glCode}/entries",
    response_model=ApiResponse,
    summary="Statutory GST Payable Data Grid",
    description=(
        "Returns the paginated 13-column GST tax matrix for a statutory liability account. "
        "Credit entries (Journal) are triggered by sales invoices; "
        "debit entries (Payment) are triggered by government challan remittances. "
        "taxableAmount is the pre-GST revenue base derived from the ledger amount and the fixed rate. "
        "search scans voucher number, narration, and invoice number."
    ),
)
async def get_statutory_gst_entries(
    glCode: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(100, ge=1, le=500, description="Rows per page (max 500)."),
    search: str | None = Query(
        None, description="Wildcard search across voucher number, narration, and invoice number."
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_statutory_gst_entries(
        db,
        gl_code=glCode,
        page=page,
        limit=limit,
        search=search,
    )
    return success_response(data.model_dump())


@router.get(
    "/statutory-liability/{glCode}/footer",
    response_model=ApiResponse,
    summary="Statutory GST Payable Footer / Summary",
    description=(
        "Returns aggregated totals for a GST statutory liability account: "
        "totalDebit (challan payments to government), totalCredit (invoices booked), "
        "outstandingLiability (tax still owed to government), and transactionCount."
    ),
)
async def get_statutory_gst_footer(
    glCode: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_statutory_gst_footer(db, gl_code=glCode)
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Revenue / Direct Income Ledger (R1001XXX) — EP 15.3 / 15.4 / 15.5
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/revenue/{gl_code}/header",
    response_model=ApiResponse,
    summary="Revenue Ledger Header",
    description=(
        "Returns the title-header block for a Direct Income GL account in the R1001XXX range. "
        "Resolves the human-readable ledger name, active financial year, current period, "
        "and GST applicability flag. "
        "**Special case: R1001002 (Exempt) returns gstApplicable=false**, which downstream "
        "components use to suppress input-tax calculation blocks. "
        "All other R1001XXX codes return gstApplicable=true. "
        "Folder codes and non-REVENUE accounts are rejected."
    ),
)
async def get_revenue_header(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_revenue_header(db, gl_code=gl_code)
    return success_response(data.model_dump())


@router.get(
    "/revenue/{gl_code}/entries",
    response_model=ApiResponse,
    summary="Revenue Ledger Data Grid",
    description=(
        "Returns the paginated 16-column income tracking matrix for a Direct Income GL account. "
        "Credit entries (CR) represent recognized income; Debit entries (DR) represent "
        "reversals or refunds. The balance column is formatted as '850000.00 CR' by default. "
        "entryType filter accepts: 'Sales Invoice' | 'Credit Note' | 'Debit Note' | 'Journal Entry'. "
        "search scans voucher number and customer name."
    ),
)
async def get_revenue_entries(
    gl_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(100, ge=1, le=500, description="Rows per page (max 500)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this date (YYYY-MM-DD)."),
    toDate: date | None = Query(None, description="Filter entries on or before this date (YYYY-MM-DD)."),
    entryType: str | None = Query(
        None,
        description="Filter by entry type: 'Sales Invoice' | 'Credit Note' | 'Debit Note' | 'Journal Entry'.",
    ),
    search: str | None = Query(
        None,
        description="Wildcard search across voucher number and customer name.",
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_revenue_entries(
        db,
        gl_code=gl_code,
        page=page,
        limit=limit,
        from_date=fromDate,
        to_date=toDate,
        entry_type=entryType,
        search=search,
    )
    return success_response(data.model_dump())


@router.get(
    "/revenue/{gl_code}/footer",
    response_model=ApiResponse,
    summary="Revenue Ledger Footer / Summary",
    description=(
        "Returns pre-compiled income rollups for a Direct Income GL account: "
        "totalCredit (income recognized), totalDebit (reversals/refunds), "
        "netRevenue (credit minus debit), transactionCount, and avgTransactionValue. "
        "Avoids client-side reduce over the full paginated entries grid."
    ),
)
async def get_revenue_footer(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_revenue_footer(db, gl_code=gl_code)
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Unified Internal Expense Ledger — EP 17.3 / 17.4 / 17.5
# Supported GL codes: X1001002001 (Travel), X1001002002 (Hotel),
#                     X1001002003 (Parking), X1001003001 (Food & Refreshment)
# Also serves Rent Expense (X2001002002) — EP 22, and Branch Conveyance Expense
# (X2001003) — EP 21, each with its own ledger's response shape.
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/expense/internal/{gl_code}/header",
    response_model=ApiResponse,
    summary="Internal Expense Ledger Header",
    description=(
        "Returns the green dashboard header for a unified internal expense account. "
        "Supported GL codes: X1001002001 (Travel), X1001002002 (Hotel Accommodation), "
        "X1001002003 (Parking Charges), X1001003001 (Food & Refreshment), "
        "X2001002002 (Branch Office Rent), X2001003 (Branch Conveyance, same data as /expense/conveyance/*). "
        "Returns 400 UNSUPPORTED_GL_CODE for any other code."
    ),
)
async def get_internal_expense_header(
    gl_code: str,
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_internal_expense_header(db, gl_code=gl_code)
    return success_response(data.model_dump())


@router.get(
    "/expense/internal/{gl_code}/entries",
    response_model=ApiResponse,
    summary="Internal Expense Ledger Data Grid",
    description=(
        "Returns the paginated 17-column internal expense matrix for a supported GL code. "
        "Each row includes employee nesting (name + id), settlement reference, "
        "cost center, site, customer, state, attachment count, and status. "
        "Supports date range, search (voucher, narration, employee, site), and cost-center filters."
    ),
)
async def get_internal_expense_entries(
    gl_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(100, ge=1, le=500, description="Rows per page (max 500)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this date."),
    toDate: date | None = Query(None, description="Filter entries on or before this date."),
    search: str | None = Query(
        None,
        description="Search across voucher number, narration, employee name, site, customer, and settlement ref.",
    ),
    costCenter: str | None = Query(
        None,
        description="Filter by cost center name (partial match).",
    ),
    status: str | None = Query(
        None,
        description=(
            "Rent Expense (X2001002002) only: filter by status — "
            "'Posted' | 'Approved' | 'Reversed' | 'All'."
        ),
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_internal_expense_entries(
        db,
        gl_code=gl_code,
        page=page,
        limit=limit,
        search=search,
        from_date=fromDate,
        to_date=toDate,
        cost_center=costCenter,
        status_filter=status,
    )
    return success_response(data.model_dump())


@router.get(
    "/expense/internal/{gl_code}/footer",
    response_model=ApiResponse,
    summary="Internal Expense Ledger Footer",
    description=(
        "Returns aggregated totals for the internal expense account: "
        "total debit (expenses incurred), total credit (reversals), "
        "and closing balance. All values formatted as Indian Rupee strings. "
        "For Rent Expense (X2001002002), also accepts fromDate/toDate/costCenter/site/status "
        "filters to compute dynamic totals matching the filtered entries."
    ),
)
async def get_internal_expense_footer(
    gl_code: str,
    fromDate: date | None = Query(None, description="Rent Expense only: filter entries on or after this date."),
    toDate: date | None = Query(None, description="Rent Expense only: filter entries on or before this date."),
    costCenter: str | None = Query(None, description="Rent Expense only: filter by cost center name (partial match)."),
    site: str | None = Query(None, description="Rent Expense only: filter by site name (partial match)."),
    status: str | None = Query(
        None,
        description="Rent Expense only: filter by status — 'Posted' | 'Approved' | 'Reversed' | 'All'.",
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_internal_expense_footer(
        db,
        gl_code=gl_code,
        from_date=fromDate,
        to_date=toDate,
        cost_center=costCenter,
        site=site,
        status_filter=status,
    )
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# HK Materials Expense Ledger — EP 18.1 / 18.2
# GL Code: X1001004001
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/expense/hk-materials/header",
    response_model=ApiResponse,
    summary="HK Materials Expense Header & Summary",
    description=(
        "Returns account metadata and 4 summary cards for the HK Materials expense "
        "account X1001004001: Total Expenses (sum of DR), Total Reversals (sum of CR), "
        "Net Expense, and Transaction Count. "
        "Returns 404 GL_NOT_FOUND if the account does not exist in the chart of accounts."
    ),
)
async def get_hk_materials_header(
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_hk_materials_header(db)
    return success_response(data.model_dump())


@router.get(
    "/expense/hk-materials/entries",
    response_model=ApiResponse,
    summary="HK Materials Expense Data Grid",
    description=(
        "Returns the paginated 13-column expense matrix for HK Materials (X1001004001). "
        "Each row maps an expense entry to its vendor name, invoice number, cost center, "
        "customer, site, and state. "
        "entryType filter accepts: Expense | Reversal | Journal. "
        "vendorName filter applies a partial match on the vendor sub-ledger name. "
        "Totals (totalDebit, totalCredit, closingBalance) are computed over all matched "
        "rows — not just the current page."
    ),
)
async def get_hk_materials_entries(
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(100, ge=1, le=500, description="Rows per page (max 500)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this date (YYYY-MM-DD)."),
    toDate: date | None = Query(None, description="Filter entries on or before this date (YYYY-MM-DD)."),
    search: str | None = Query(
        None,
        description="Search across voucher number, narration, invoice number, vendor, customer, site, state.",
    ),
    entryType: str | None = Query(
        None,
        description="Filter by entry type: Expense | Reversal | Journal.",
    ),
    vendorName: str | None = Query(
        None,
        description="Filter by vendor name (partial match, case-insensitive).",
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_hk_materials_entries(
        db,
        page=page,
        limit=limit,
        search=search,
        from_date=fromDate,
        to_date=toDate,
        entry_type=entryType,
        vendor_name=vendorName,
    )
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Salary & Wages Expense Ledger (X2001001001) — EP 19
# ──────────────────────────────────────────────────────────────────────────────

@router.get(
    "/expense/salary-wages/header",
    response_model=ApiResponse,
    summary="Salary & Wages Expense Header",
    description=(
        "Returns static top-level metadata for the Salary & Wages Direct Expense "
        "account (X2001001001): GL code, account name, account type, active financial "
        "year, and opening balance. Opening balance is null when no opening entry exists."
    ),
)
async def get_salary_wages_header(
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_salary_wages_header(db)
    return success_response(data.model_dump())


@router.get(
    "/expense/salary-wages/entries",
    response_model=ApiResponse,
    summary="Salary & Wages Expense Data Grid",
    description=(
        "Returns the paginated 16-column payroll execution matrix for the Salary & Wages "
        "Expense account (X2001001001). Each row maps a payroll JV or payment to its "
        "counterparty liability ledger (e.g. SALARY PAYABLE L2002001). "
        "Filter by department (partial match on Employee.department) or "
        "costCenter (partial match on CostCenter name). "
        "Date range uses startDate / endDate (YYYY-MM-DD)."
    ),
)
async def get_salary_wages_entries(
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(100, ge=1, le=100, description="Rows per page (max 100)."),
    department: str | None = Query(None, description="Filter by department (partial match)."),
    costCenter: str | None = Query(None, description="Filter by cost center name (partial match)."),
    startDate: date | None = Query(None, description="Include entries on or after this date (YYYY-MM-DD)."),
    endDate: date | None = Query(None, description="Include entries on or before this date (YYYY-MM-DD)."),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_salary_wages_entries(
        db,
        page=page,
        limit=limit,
        department=department,
        cost_center=costCenter,
        start_date=startDate,
        end_date=endDate,
    )
    return success_response(data.model_dump())


@router.get(
    "/expense/salary-wages/footer",
    response_model=ApiResponse,
    summary="Salary & Wages Expense Footer",
    description=(
        "Returns the three summary tiles for the Salary & Wages Expense account: "
        "closing balance (debit total minus credit total), total transaction count, "
        "total expense (sum of all DR entries), and total credit (sum of all CR reversals)."
    ),
)
async def get_salary_wages_footer(
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_salary_wages_footer(db)
    return success_response(data.model_dump())


# ──────────────────────────────────────────────────────────────────────────────
# Conveyance Expense Ledger (X2001003) — EP 21
# ──────────────────────────────────────────────────────────────────────────────
@router.get(
    "/expense/conveyance/header",
    response_model=ApiResponse,
    summary="Conveyance Expense Ledger Header",
    description=(
        "Returns top-level operating expense metadata, period analytics, and opening "
        "balance for the branch conveyance expense account (X2001003)."
    ),
)
async def get_conveyance_expense_header(
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_conveyance_expense_header(db)
    return success_response(data.model_dump())


@router.get(
    "/expense/conveyance/entries",
    response_model=ApiResponse,
    summary="Conveyance Expense Ledger Data Grid",
    description=(
        "Returns the paginated conveyance expense tracking matrix for X2001003. "
        "Debit rows (Expense) record approved travel claims; credit rows (Settlement) "
        "record claim reversals/corrections. Page 1 always includes a synthetic "
        "opening-balance row unless entryType excludes it."
    ),
)
async def get_conveyance_expense_entries(
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(50, ge=1, le=200, description="Rows per page (max 200)."),
    fromDate: date | None = Query(None, description="Filter entries on or after this date."),
    toDate: date | None = Query(None, description="Filter entries on or before this date."),
    entryType: str | None = Query(
        None, description="Filter by entry type: 'expense' | 'settlement' | 'opening' | 'All'."
    ),
    costCenter: str | None = Query(None, description="Filter by cost center code."),
    employee: str | None = Query(None, description="Filter by employee ID or name search term."),
    statusFilter: str | None = Query(
        None, alias="status", description="Filter by status: 'Posted' | 'Reversed' | 'All'."
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    if entryType is not None and entryType.lower() not in ("expense", "settlement", "opening", "all"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_ENTRY_TYPE",
                "message": "entryType must be 'expense', 'settlement', 'opening', or 'All'.",
                "entryType": entryType,
            },
        )
    if statusFilter is not None and statusFilter.lower() not in ("posted", "reversed", "all"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_STATUS",
                "message": "status must be 'Posted', 'Reversed', or 'All'.",
                "status": statusFilter,
            },
        )
    data = await service.get_conveyance_expense_entries(
        db,
        page=page,
        limit=limit,
        from_date=fromDate,
        to_date=toDate,
        entry_type_filter=entryType,
        cost_center=costCenter,
        employee=employee,
        status_filter=statusFilter,
    )
    return success_response(data.model_dump())


@router.get(
    "/expense/conveyance/footer",
    response_model=ApiResponse,
    summary="Conveyance Expense Ledger Footer / Summary",
    description=(
        "Returns macro rollups for the conveyance expense account (X2001003): total "
        "debit (expenses booked), total credit (reversals/adjustments), net expense "
        "amount, closing balance, total claims processed, and total reversals. "
        "Accepts the same filters as the entries endpoint to compute dynamic totals "
        "matching the filtered result set."
    ),
)
async def get_conveyance_expense_footer(
    fromDate: date | None = Query(None, description="Filter entries on or after this date."),
    toDate: date | None = Query(None, description="Filter entries on or before this date."),
    costCenter: str | None = Query(None, description="Filter by cost center code."),
    employee: str | None = Query(None, description="Filter by employee ID or name search term."),
    statusFilter: str | None = Query(
        None, alias="status", description="Filter by status: 'Posted' | 'Reversed' | 'All'."
    ),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    if statusFilter is not None and statusFilter.lower() not in ("posted", "reversed", "all"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_STATUS",
                "message": "status must be 'Posted', 'Reversed', or 'All'.",
                "status": statusFilter,
            },
        )
    data = await service.get_conveyance_expense_footer(
        db,
        from_date=fromDate,
        to_date=toDate,
        cost_center=costCenter,
        employee=employee,
        status_filter=statusFilter,
    )
    return success_response(data.model_dump())


# Branch-wise salary ledgers (X1001{bbb}{nnn} / L2002{bbb}{nnn}) - posted by erp_accounts' payroll
# branch salary lock JV. Kept in its own module; mounted here so it shares this router's prefix/auth.
from app.master.ledger.branch_salary_router import router as branch_salary_router  # noqa: E402

router.include_router(branch_salary_router)

# Non-PO ledgers (X2003001 expense / L2001003 liability) - posted by erp_accounts' Non-PO expense
# module. Kept in its own module; mounted here so it shares this router's prefix/auth.
from app.master.ledger.non_po_router import router as non_po_router  # noqa: E402

router.include_router(non_po_router)
