"""Non-PO ledger endpoints (spec §23), mounted on the ledger router:
/api/v1/account-master/ledger/non-po-expense/{glCode}/summary|entries   (X2003001)
/api/v1/account-master/ledger/non-po-liability/{glCode}/summary|entries (L2001003)
Auth comes from the ledger router's include in app/main.py; each route also requires the user."""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.auth.schemas import TokenPayload
from app.database import get_db
from app.master.ledger import non_po_service as service
from app.master.ledger.non_po_service import EXPENSE_LEDGER, LIABILITY_LEDGER, Filters
from app.shared.schemas import ApiResponse, success_response

router = APIRouter()

_FROM = "Include entries on or after this date. Defaults to the start of the financial year."
_TO = "Include entries on or before this date. Defaults to the end of the financial year."
_CC = "Cost centre code, e.g. BR120 (exact, case-insensitive)."
_STATE = "Site state, e.g. Maharashtra (exact, case-insensitive)."
_BILLABLE = "Yes = client-billable claims only; No = non-billable only."
_REVERSED = "When true, reversal journals and the journals they reversed are included (they net to zero)."
_SUMMARY_NOTES = (
    " Opening balance = the financial year's opening balance plus filtered postings before fromDate; "
    "the year's account-level opening balance is left out when costCenter, siteState or billable is set, "
    "since it cannot be split by those. 400 INVALID_GL_CODE for folder or out-of-range codes."
)
_ENTRIES_NOTES = (
    " Running balance follows the filtered rows from the opening balance, so it matches the summary for "
    "the same filters; search and entryType only pick rows. With sortBy=date and no search, an Opening "
    "row (rowType=opening) is the first row (asc) or last row (desc) and counts toward pagination."
)


def _filters(fromDate, toDate, costCenter, siteState, billable, includeReversed) -> Filters:
    return Filters(from_date=fromDate, to_date=toDate, cost_center=costCenter or None,
                   site_state=siteState or None, billable=billable, include_reversed=includeReversed)


# ── 23.2 / 23.3 — Non-PO Expense Ledger (X2003001) ─────────────────────────────────────────────

@router.get(
    "/non-po-expense/{gl_code}/summary",
    response_model=ApiResponse,
    summary="Non-PO Expense Ledger Summary",
    description=(
        "Header details, summary cards (opening, total debit/credit, closing DR balance) and filter options "
        "for a postable Non-PO Expense ledger (X2003XXX, e.g. X2003001)." + _SUMMARY_NOTES
    ),
)
async def get_non_po_expense_summary(
    gl_code: str,
    fromDate: date | None = Query(None, description=_FROM),
    toDate: date | None = Query(None, description=_TO),
    costCenter: str | None = Query(None, description=_CC),
    siteState: str | None = Query(None, description=_STATE),
    billable: Literal["Yes", "No"] | None = Query(None, description=_BILLABLE),
    includeReversed: bool = Query(False, description=_REVERSED),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_summary(
        db, EXPENSE_LEDGER, gl_code=gl_code,
        filters=_filters(fromDate, toDate, costCenter, siteState, billable, includeReversed),
    )
    return success_response(data.model_dump())


@router.get(
    "/non-po-expense/{gl_code}/entries",
    response_model=ApiResponse,
    summary="Non-PO Expense Ledger Entries",
    description=(
        "Paginated Non-PO expense postings: EV voucher, claim, cost centre, site, site state, expense type, "
        "billable/client, beneficiary, debit (base expense excl. GST), credit, running DR balance, narration, "
        "approving AM, attachment count and dataCompleteness." + _ENTRIES_NOTES
    ),
)
async def get_non_po_expense_entries(
    gl_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(20, ge=1, le=100, description="Rows per page (max 100)."),
    fromDate: date | None = Query(None, description=_FROM),
    toDate: date | None = Query(None, description=_TO),
    entryType: Literal["Opening", "Expense Voucher", "Reversal"] | None = Query(None),
    costCenter: str | None = Query(None, description=_CC),
    siteState: str | None = Query(None, description=_STATE),
    billable: Literal["Yes", "No"] | None = Query(None, description=_BILLABLE),
    search: str | None = Query(None, description="Matches voucher no, claim id, site, client, beneficiary, narration."),
    sortBy: Literal["date", "debit", "voucherNo"] = Query("date"),
    sortOrder: Literal["asc", "desc"] = Query("asc"),
    includeReversed: bool = Query(False, description=_REVERSED),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_entries(
        db, EXPENSE_LEDGER, gl_code=gl_code,
        filters=_filters(fromDate, toDate, costCenter, siteState, billable, includeReversed),
        page=page, limit=limit, entry_type=entryType, search=search, sort_by=sortBy, sort_order=sortOrder,
    )
    return success_response(data.model_dump())


# ── 23.6 / 23.7 — Non-PO Liability Ledger (L2001003) ───────────────────────────────────────────

@router.get(
    "/non-po-liability/{gl_code}/summary",
    response_model=ApiResponse,
    summary="Non-PO Liability Ledger Summary",
    description=(
        "Header details, summary cards (opening, total debit/credit, closing CR balance) and filter options "
        "for the Non-PO Liability ledger L2001003. Bank account, IFSC and UTR are never returned."
        + _SUMMARY_NOTES
    ),
)
async def get_non_po_liability_summary(
    gl_code: str,
    fromDate: date | None = Query(None, description=_FROM),
    toDate: date | None = Query(None, description=_TO),
    costCenter: str | None = Query(None, description=_CC),
    siteState: str | None = Query(None, description=_STATE),
    billable: Literal["Yes", "No"] | None = Query(None, description=_BILLABLE),
    includeReversed: bool = Query(False, description=_REVERSED),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_summary(
        db, LIABILITY_LEDGER, gl_code=gl_code,
        filters=_filters(fromDate, toDate, costCenter, siteState, billable, includeReversed),
    )
    return success_response(data.model_dump())


@router.get(
    "/non-po-liability/{gl_code}/entries",
    response_model=ApiResponse,
    summary="Non-PO Liability Ledger Entries",
    description=(
        "Paginated Non-PO liability postings: Voucher Accrued (CR, gross payable incl. GST, when the AM posts "
        "the EV), Payment (DR, on release) and Reversal, with claim, cost centre, site, state, billable/client, "
        "beneficiary, running CR balance, narration, approver and attachment count. Bank account, IFSC and UTR "
        "are never returned." + _ENTRIES_NOTES
    ),
)
async def get_non_po_liability_entries(
    gl_code: str,
    page: int = Query(1, ge=1, description="Page number (1-based)."),
    limit: int = Query(20, ge=1, le=100, description="Rows per page (max 100)."),
    fromDate: date | None = Query(None, description=_FROM),
    toDate: date | None = Query(None, description=_TO),
    entryType: Literal["Opening", "Voucher Accrued", "Payment", "Reversal"] | None = Query(None),
    costCenter: str | None = Query(None, description=_CC),
    siteState: str | None = Query(None, description=_STATE),
    billable: Literal["Yes", "No"] | None = Query(None, description=_BILLABLE),
    search: str | None = Query(None, description="Matches voucher no, claim id, site, client, beneficiary, narration."),
    sortBy: Literal["date", "debit", "voucherNo"] = Query("date"),
    sortOrder: Literal["asc", "desc"] = Query("asc"),
    includeReversed: bool = Query(False, description=_REVERSED),
    db: AsyncSession = Depends(get_db),
    _user: TokenPayload = Depends(get_current_user),
):
    data = await service.get_entries(
        db, LIABILITY_LEDGER, gl_code=gl_code,
        filters=_filters(fromDate, toDate, costCenter, siteState, billable, includeReversed),
        page=page, limit=limit, entry_type=entryType, search=search, sort_by=sortBy, sort_order=sortOrder,
    )
    return success_response(data.model_dump())
