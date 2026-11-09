import re
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import Date, Integer, and_, case, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from sqlalchemy.orm import aliased

from app.identity.models import User
from app.journal.models import JournalAttachment, JournalEntry, LedgerEntry
from app.ledger.models import AccountOpeningBalance, SubLedger
from app.master.accounts.models import Account
from app.master.cost_centers.models import CostCenter
from app.master.employees.models import Employee
from app.master.financial_years.models import FinancialYear
from app.master.banks.models import AcmBank
from app.master.ledger.models import AssetCategory, Client, FixedAsset, PrepaidExpense, RelieverExpenseEntry as RelieverExpenseModel, TdsPayableEntry, TdsReceivableEntry, Vendor
from app.master.ledger.schemas import (
    AdditionalInfo,
    AssetHistoryEvent,
    AssetMetadata,
    BankEntriesData,
    BankFooterData,
    BankHeaderData,
    BankLedgerEntry,
    ConveyancePayableEntry,
    ConveyancePayableEntriesData,
    ConveyancePayableFooterData,
    ConveyancePayableHeaderData,
    EmployeeAdvanceEntry,
    EmployeeRelieverEntry,
    EmployeeRelieverEntriesData,
    EmployeeRelieverFooterData,
    EmployeeRelieverHeaderData,
    EmployeeEntriesData,
    EmployeeFooterData,
    EmployeeHeaderData,
    EmployeeLedgerListData,
    EmployeeLedgerListItem,
    EmployeeOpeningBalance,
    FinancialRules,
    FixedAssetDetailsData,
    FixedAssetEntry,
    FixedAssetEntriesData,
    FixedAssetHeaderDetails,
    GstInputEntry,
    GstInputEntriesData,
    GstInputFooterData,
    GstInputHeaderData,
    PaginationMeta,
    FixedAssetSummaryCards,
    FixedAssetSummaryData,
    PrepaidEntriesData,
    PrepaidFooterData,
    PrepaidLedgerEntry,
    RelieverExpenseEntry,
    RelieverExpenseEntriesData,
    RelieverExpenseFooterData,
    RelieverExpenseHeaderData,
    SalaryLiabilityEntry,
    SalaryLiabilityEntriesData,
    SalaryLiabilityFooterData,
    SalaryLiabilityHeaderData,
    SundryDebtorEntry,
    SundryDebtorEntriesData,
    SundryDebtorFooterData,
    SundryDebtorHeaderData,
    TdsLedgerEntry,
    TdsReceivableEntriesData,
    TdsReceivableFooterData,
    TdsReceivableHeaderData,
    TdsPayableGridEntry,
    TdsPayableEntriesData,
    TdsPayableFooterData,
    TdsPayableHeaderData,
    TdsSectionItem,
    MostCommonSection,
    VendorBalances,
    VendorCategoryBreakdown,
    VendorEntriesData,
    VendorFooterData,
    VendorHeaderData,
    VendorInfo,
    VendorLedgerEntry,
    VendorSummary,
    GstPayableHeaderData,
    GstPayableEntry,
    GstPayableEntriesData,
    GstPayableFooterData,
    RevenueHeaderData,
    RevenueEntry,
    RevenueEntriesData,
    RevenueFooterData,
    InternalExpenseStats,
    InternalExpenseHeaderData,
    InternalExpenseEmployee,
    InternalExpenseEntry,
    InternalExpenseEntriesData,
    InternalExpenseFooterData,
    RentExpenseStats,
    RentExpenseHeaderData,
    RentExpenseVendor,
    RentExpenseEntry,
    RentExpenseEntriesData,
    RentExpenseFooterData,
    HkMaterialsEntry,
    HkMaterialsEntriesData,
    HkMaterialsHeaderData,
    HkMaterialsSummary,
    HkMaterialsTotals,
    SalaryWagesHeaderData,
    SalaryWagesEntry,
    SalaryWagesEntriesData,
    SalaryWagesFooterData,
    ConveyanceExpenseStats,
    ConveyanceExpenseHeaderData,
    ConveyanceExpenseEmployee,
    ConveyanceExpenseEntry,
    ConveyanceExpenseEntriesData,
    ConveyanceExpenseFooterData,
)
from app.master.sites.models import Site

# Human-readable action label per voucher type (used in asset history).
_VOUCHER_ACTION: dict[str, str] = {
    "PURCHASE_VOUCHER": "Purchase Posted",
    "JOURNAL_VOUCHER":  "Journal Entry",
    "PAYMENT_VOUCHER":  "Payment Posted",
    "RECEIPT_VOUCHER":  "Receipt Posted",
    "SALES_VOUCHER":    "Sale Posted",
}

_FA_GL_PATTERN = re.compile(r"^A1.+$")

# Allowed sortBy values mapped to ORM column expressions.
_SORT_COLUMNS = {
    "date":          JournalEntry.date,
    "purchaseValue": FixedAsset.purchase_value,
    "netBookValue":  FixedAsset.net_book_value,
    "assetTag":      FixedAsset.asset_tag,
}


# ──────────────────────────────────────────────────────────────────────────────
# Shared helpers
# ──────────────────────────────────────────────────────────────────────────────
def _validate_date_range(from_date: date | None, to_date: date | None) -> None:
    if from_date and to_date and from_date > to_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_DATE_RANGE",
                "message": f"fromDate ({from_date}) must not be after toDate ({to_date}).",
                "fromDate": str(from_date),
                "toDate": str(to_date),
            },
        )


def _validate_gl_code_format(gl_code: str) -> None:
    if gl_code.upper() == "A1":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "GL_FOLDER_NOT_ALLOWED",
                "message": (
                    "A1 is a folder account and cannot be used as a fixed-asset ledger. "
                    "Provide a postable leaf code within the A1XXX range (e.g. A1001)."
                ),
                "glCode": gl_code,
            },
        )
    if not _FA_GL_PATTERN.match(gl_code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_FA_GL_CODE",
                "message": (
                    "glCode must be within the fixed-asset A1XXX range. "
                    "Codes must start with 'A1' followed by at least one character."
                ),
                "glCode": gl_code,
            },
        )


async def _resolve_fa_account(
    db: AsyncSession, gl_code: str
) -> tuple[Account, AssetCategory]:
    """Validate gl_code and return (account, asset_category) or raise HTTP errors."""
    _validate_gl_code_format(gl_code)

    account = (
        await db.execute(select(Account).where(Account.gl_code == gl_code))
    ).scalar_one_or_none()
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{gl_code}' does not exist.",
                "glCode": gl_code,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": (
                    f"'{gl_code}' is a folder/group account (isPostable=false). "
                    "Only postable leaf accounts accept asset postings."
                ),
                "glCode": gl_code,
            },
        )
    if account.nature != "ASSET":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_ASSET",
                "message": (
                    f"'{gl_code}' has nature='{account.nature}'. "
                    "Fixed-asset summary requires an ASSET-nature GL account."
                ),
                "glCode": gl_code,
            },
        )

    asset_category = (
        await db.execute(
            select(AssetCategory).where(AssetCategory.account_id == account.id)
        )
    ).scalar_one_or_none()
    if asset_category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "FA_CATEGORY_NOT_CONFIGURED",
                "message": (
                    f"No asset category found for GL account '{gl_code}'. "
                    "Create an AssetCategory entry to enable this endpoint."
                ),
                "glCode": gl_code,
            },
        )

    return account, asset_category


# ──────────────────────────────────────────────────────────────────────────────
# EP1 — Fixed Asset Ledger Summary
# ──────────────────────────────────────────────────────────────────────────────
async def get_fixed_asset_summary(
    db: AsyncSession,
    *,
    gl_code: str,
    as_of_date: date | None,
    include_disposed: bool,
) -> FixedAssetSummaryData:
    account, asset_category = await _resolve_fa_account(db, gl_code)
    effective_date = as_of_date or date.today()

    agg_q = (
        select(
            func.count().label("total_assets"),
            func.coalesce(
                func.sum(case((FixedAsset.asset_status == "ACTIVE", 1), else_=0)),
                0,
            ).label("active_assets"),
            func.coalesce(
                func.sum(FixedAsset.purchase_value), Decimal("0")
            ).label("total_purchase_value"),
            func.coalesce(
                func.sum(FixedAsset.accumulated_dep), Decimal("0")
            ).label("total_depreciation"),
        )
        .where(
            FixedAsset.asset_category_id == asset_category.id,
            FixedAsset.is_reversed.is_(False) | FixedAsset.is_reversed.is_(None),
            cast(FixedAsset.created_at, Date) <= effective_date,
        )
    )
    if not include_disposed:
        agg_q = agg_q.where(FixedAsset.asset_status == "ACTIVE")

    row = (await db.execute(agg_q)).one()

    total_purchase_value: Decimal = row.total_purchase_value or Decimal("0")
    total_depreciation: Decimal = row.total_depreciation or Decimal("0")

    generated_at = datetime.combine(effective_date, datetime.min.time()).replace(
        tzinfo=timezone.utc
    )
    return FixedAssetSummaryData(
        generatedAt=generated_at,
        currency="INR",
        headerDetails=FixedAssetHeaderDetails(
            assetCode=account.gl_code,
            assetCategory=account.name,
            glAccountCode=account.gl_code,
            accountName=account.name,
            depreciationRate=f"{asset_category.depreciation_rate:g}%",
            depreciationMethod=asset_category.depreciation_method,
            totalAssets=row.total_assets or 0,
            activeAssets=int(row.active_assets or 0),
        ),
        summaryCards=FixedAssetSummaryCards(
            totalPurchaseValue=total_purchase_value,
            accumulatedDepreciation=total_depreciation,
            netBookValue=total_purchase_value - total_depreciation,
        ),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP2 — Fixed Asset Ledger Data Grid (Paginated)
# ──────────────────────────────────────────────────────────────────────────────
async def get_fixed_asset_entries(
    db: AsyncSession,
    *,
    gl_code: str,
    page: int,
    limit: int,
    from_date: date | None,
    to_date: date | None,
    as_of_date: date | None,
    entry_type: str | None,
    asset_status: str | None,
    asset_tag: str | None,
    sort_by: str,
    sort_order: str,
    include_reversed: bool,
) -> FixedAssetEntriesData:
    _validate_date_range(from_date, to_date)
    _, asset_category = await _resolve_fa_account(db, gl_code)

    # Correlated subquery: attachment count per journal entry.
    attachment_count_sq = (
        select(func.count(JournalAttachment.id))
        .where(JournalAttachment.journal_entry_id == FixedAsset.journal_entry_id)
        .correlate(FixedAsset)
        .scalar_subquery()
    )

    # PRD §2.1: description is auto-formatted as "Fixed Asset:- [Vendor Name]".
    description_expr = case(
        (
            FixedAsset.vendor_name.is_not(None),
            func.concat("Fixed Asset:- ", FixedAsset.vendor_name),
        ),
        (JournalEntry.narration.is_not(None), JournalEntry.narration),
        else_=None,
    ).label("description")

    base_q = (
        select(
            FixedAsset.entry_uuid.label("entry_uuid"),
            JournalEntry.date.label("date"),
            JournalEntry.voucher_number.label("voucher_number"),
            JournalEntry.voucher_type.label("entry_type"),
            JournalEntry.status.label("entry_status"),
            FixedAsset.asset_tag.label("asset_tag"),
            FixedAsset.asset_status.label("asset_status"),
            FixedAsset.state.label("state"),
            FixedAsset.purchase_value.label("purchase_value"),
            FixedAsset.accumulated_dep.label("accumulated_dep"),
            FixedAsset.net_book_value.label("net_book_value"),
            FixedAsset.data_completeness.label("data_completeness"),
            SubLedger.name.label("customer"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
            description_expr,
            attachment_count_sq.label("attachments"),
        )
        .join(JournalEntry, FixedAsset.journal_entry_id == JournalEntry.id)
        .outerjoin(SubLedger, FixedAsset.customer_id == SubLedger.id)
        .outerjoin(Site, FixedAsset.site_id == Site.id)
        .outerjoin(CostCenter, FixedAsset.cost_center_id == CostCenter.id)
        .where(FixedAsset.asset_category_id == asset_category.id)
    )

    # ── Filters ──────────────────────────────────────────────────────────────
    if not include_reversed:
        base_q = base_q.where(
            FixedAsset.is_reversed.is_(False) | FixedAsset.is_reversed.is_(None)
        )
    if from_date:
        base_q = base_q.where(JournalEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(JournalEntry.date <= to_date)
    if as_of_date:
        base_q = base_q.where(cast(FixedAsset.created_at, Date) <= as_of_date)
    if entry_type:
        base_q = base_q.where(JournalEntry.voucher_type == entry_type)
    if asset_status:
        base_q = base_q.where(FixedAsset.asset_status == asset_status)
    if asset_tag:
        base_q = base_q.where(FixedAsset.asset_tag.ilike(f"%{asset_tag}%"))

    # ── Count ────────────────────────────────────────────────────────────────
    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    # ── Sort + Paginate ───────────────────────────────────────────────────────
    sort_col = _SORT_COLUMNS.get(sort_by, JournalEntry.date)
    order_expr = sort_col.desc() if sort_order.lower() == "desc" else sort_col.asc()

    rows = (
        await db.execute(
            base_q.order_by(order_expr).offset((page - 1) * limit).limit(limit)
        )
    ).all()

    entries = [
        FixedAssetEntry(
            entryId=str(row.entry_uuid),
            assetId=str(row.entry_uuid),
            date=row.date,
            voucherNo=row.voucher_number,
            voucherLink=None,
            assetTag=row.asset_tag,
            description=row.description,
            customer=row.customer,
            site=row.site,
            state=row.state,
            costCenter=row.cost_center,
            entryType=row.entry_type,
            purchaseValue=row.purchase_value or Decimal("0"),
            depreciation=row.accumulated_dep or Decimal("0"),
            netBookValue=row.net_book_value or Decimal("0"),
            entryStatus=row.entry_status,
            assetStatus=row.asset_status,
            attachments=row.attachments or 0,
            dataCompleteness=row.data_completeness,
        )
        for row in rows
    ]

    return FixedAssetEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP3 — Fixed Asset Entry Details (Row Expansion)
# ──────────────────────────────────────────────────────────────────────────────
async def get_fixed_asset_details(
    db: AsyncSession,
    *,
    entry_id: str,
) -> FixedAssetDetailsData:
    # Validate UUID format before hitting the DB.
    try:
        entry_uuid = UUID(entry_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "ENTRY_NOT_FOUND",
                "message": f"No fixed-asset entry found for id '{entry_id}'.",
                "entryId": entry_id,
            },
        )

    # Single JOIN query — all detail fields in one round-trip.
    row = (
        await db.execute(
            select(
                FixedAsset.entry_uuid,
                FixedAsset.vendor_name,
                FixedAsset.asset_tag,
                FixedAsset.state,
                FixedAsset.serial_number,
                FixedAsset.location,
                FixedAsset.warranty,
                FixedAsset.department,
                FixedAsset.custodian,
                FixedAsset.insurance,
                FixedAsset.amc_status,
                FixedAsset.salvage_value,
                FixedAsset.remarks,
                FixedAsset.purchase_value,
                FixedAsset.accumulated_dep,
                Account.gl_code,
                AssetCategory.depreciation_rate,
                AssetCategory.depreciation_method,
                AssetCategory.useful_life_years,
                JournalEntry.date.label("voucher_date"),
                JournalEntry.voucher_number,
                JournalEntry.voucher_type,
                JournalEntry.narration,
                JournalEntry.source_ref_no,
                JournalEntry.approved_by,
                SubLedger.name.label("customer"),
                Site.name.label("site"),
                CostCenter.name.label("cost_center"),
            )
            .join(Account, FixedAsset.account_id == Account.id)
            .join(AssetCategory, FixedAsset.asset_category_id == AssetCategory.id)
            .join(JournalEntry, FixedAsset.journal_entry_id == JournalEntry.id)
            .outerjoin(SubLedger, FixedAsset.customer_id == SubLedger.id)
            .outerjoin(Site, FixedAsset.site_id == Site.id)
            .outerjoin(CostCenter, FixedAsset.cost_center_id == CostCenter.id)
            .where(FixedAsset.entry_uuid == entry_uuid)
        )
    ).one_or_none()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "ENTRY_NOT_FOUND",
                "message": f"No fixed-asset entry found for id '{entry_id}'.",
                "entryId": entry_id,
            },
        )

    useful_life_str = (
        f"{row.useful_life_years} Years" if row.useful_life_years else None
    )

    return FixedAssetDetailsData(
        assetMetadata=AssetMetadata(
            glCode=row.gl_code,
            purchaseDate=row.voucher_date,
            serialNumber=row.serial_number,
            location=row.location,
            warranty=row.warranty,
            customer=row.customer,
            site=row.site,
            state=row.state,
            costCenter=row.cost_center,
        ),
        additionalInfo=AdditionalInfo(
            vendorName=row.vendor_name,
            invoiceNo=row.source_ref_no,
            department=row.department,
            custodian=row.custodian,
            insurance=row.insurance,
            amcStatus=row.amc_status,
            approvedBy=str(row.approved_by) if row.approved_by else None,
        ),
        financialRules=FinancialRules(
            salvageValue=row.salvage_value,
            usefulLife=useful_life_str,
            depreciationRate=f"{row.depreciation_rate:g}%",
            depreciationMethod=row.depreciation_method,
            originalCost=row.purchase_value,
            accumulatedDep=row.accumulated_dep,
        ),
        assetHistory=[
            AssetHistoryEvent(
                date=row.voucher_date,
                action=_VOUCHER_ACTION.get(row.voucher_type or "", row.voucher_type or ""),
                refId=row.voucher_number,
            )
        ],
        narration=row.narration,
        remarks=row.remarks,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Employee Advance Ledger — shared helpers
# ──────────────────────────────────────────────────────────────────────────────
_EMP_GL_PATTERN = re.compile(r"^A3001001001-EMP-\d+$")


async def _resolve_employee_sub_ledger(
    db: AsyncSession, gl_code: str
) -> SubLedger:
    if not _EMP_GL_PATTERN.match(gl_code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_EMP_GL_CODE",
                "message": (
                    "glCode must be an employee advance ledger code in the format "
                    "'A3001001001-EMP-<number>' (e.g. A3001001001-EMP-001)."
                ),
                "glCode": gl_code,
            },
        )
    sub_ledger = (
        await db.execute(
            select(SubLedger).where(
                SubLedger.gl_code == gl_code,
                SubLedger.entity_type == "EMPLOYEE",
            )
        )
    ).scalar_one_or_none()

    if sub_ledger is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "EMP_SUB_LEDGER_NOT_FOUND",
                "message": f"No employee sub-ledger found for GL code '{gl_code}'.",
                "glCode": gl_code,
            },
        )

    return sub_ledger


# ──────────────────────────────────────────────────────────────────────────────
# EC-2 — Over-Settlement Guard
# Call this before posting any Credit (settlement/receipt) entry against an
# employee advance sub-ledger. Raises HTTP 400 if the credit would exceed the
# current outstanding DR balance.
# ──────────────────────────────────────────────────────────────────────────────
async def validate_settlement_credit(
    db: AsyncSession,
    *,
    gl_code: str,
    proposed_credit: Decimal,
) -> None:
    sub_ledger = await _resolve_employee_sub_ledger(db, gl_code)

    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_credit"),
            ).where(LedgerEntry.sub_ledger_id == sub_ledger.id)
        )
    ).one()

    # Include opening balance from account_opening_balances (carry-forward from prior FY).
    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    ob_amount = Decimal("0")
    if fy:
        ob = (
            await db.execute(
                select(AccountOpeningBalance).where(
                    AccountOpeningBalance.sub_ledger_id == sub_ledger.id,
                    AccountOpeningBalance.financial_year_id == fy.id,
                )
            )
        ).scalar_one_or_none()
        if ob:
            ob_amount = ob.opening_balance if ob.balance_type == "DR" else -ob.opening_balance

    outstanding = ob_amount + (row.total_debit or Decimal("0")) - (row.total_credit or Decimal("0"))

    if outstanding <= Decimal("0"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "NO_OUTSTANDING_ADVANCE",
                "message": "Employee has no outstanding advance balance to settle.",
                "glCode": gl_code,
                "outstandingBalance": str(outstanding),
            },
        )

    if proposed_credit > outstanding:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "OVER_SETTLEMENT",
                "message": (
                    f"Settlement credit {proposed_credit} exceeds the outstanding advance "
                    f"balance of {outstanding}. Credit must not exceed the current DR balance."
                ),
                "glCode": gl_code,
                "proposedCredit": str(proposed_credit),
                "outstandingBalance": str(outstanding),
            },
        )


# ──────────────────────────────────────────────────────────────────────────────
# EP4 — Employee Advance Ledger Header
# ──────────────────────────────────────────────────────────────────────────────
async def get_employee_advance_header(
    db: AsyncSession,
    *,
    gl_code: str,
) -> EmployeeHeaderData:
    sub_ledger = await _resolve_employee_sub_ledger(db, gl_code)

    employee = (
        await db.execute(select(Employee).where(Employee.id == cast(sub_ledger.entity_id, Integer)))
    ).scalar_one_or_none()

    # Treat deactivated/deleted employee the same as missing — fall back to sub-ledger data.
    if employee and not employee.is_active:
        employee = None

    emp_name = sub_ledger.name
    emp_code = str(sub_ledger.entity_id)
    department = None
    if employee:
        emp_name = f"{employee.first_name} {employee.last_name}"
        emp_code = employee.employee_code
        department = employee.department

    fy = (
        await db.execute(
            select(FinancialYear).where(FinancialYear.is_active.is_(True))
        )
    ).scalar_one_or_none()

    fy_name = "N/A"
    period = "N/A"
    fy_id = None
    fy_start = date.today()

    if fy:
        fy_name = fy.name
        period = f"{fy.start_date.strftime('%b %Y')} - {fy.end_date.strftime('%b %Y')}"
        fy_id = fy.id
        fy_start = fy.start_date

    opening_amount = Decimal("0.00")
    opening_type = "CR"

    if fy_id:
        ob = (
            await db.execute(
                select(AccountOpeningBalance).where(
                    AccountOpeningBalance.sub_ledger_id == sub_ledger.id,
                    AccountOpeningBalance.financial_year_id == fy_id,
                )
            )
        ).scalar_one_or_none()
        if ob:
            opening_amount = ob.opening_balance
            opening_type = ob.balance_type  # DR | CR

    return EmployeeHeaderData(
        employeeId=emp_code,
        employeeName=emp_name,
        department=department,
        reportingManager="N/A",
        glAccountCode=gl_code,
        accountName=sub_ledger.name,
        financialYear=fy_name,
        period=period,
        openingBalance=EmployeeOpeningBalance(
            amount=opening_amount,
            date=fy_start,
            type=opening_type,
        ),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP5 — Employee Advance Ledger Data Grid (Paginated)
# ──────────────────────────────────────────────────────────────────────────────
async def get_employee_advance_entries(
    db: AsyncSession,
    *,
    gl_code: str,
    page: int,
    limit: int,
    from_date: date | None,
    to_date: date | None,
    entry_type: str | None,   # "Payment" | "Receipt"
    status_filter: str | None,
) -> EmployeeEntriesData:
    _validate_date_range(from_date, to_date)
    sub_ledger = await _resolve_employee_sub_ledger(db, gl_code)

    CounterpartyAccount = aliased(Account)
    CustomerSL = aliased(SubLedger)

    attachment_count_sq = (
        select(func.count(JournalAttachment.id))
        .where(JournalAttachment.journal_entry_id == LedgerEntry.journal_entry_id)
        .correlate(LedgerEntry)
        .scalar_subquery()
    )

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type.label("entry_type"),
            LedgerEntry.amount.label("amount"),
            LedgerEntry.running_balance.label("running_balance"),
            LedgerEntry.date.label("date"),
            JournalEntry.voucher_number.label("voucher_number"),
            JournalEntry.narration.label("narration"),
            JournalEntry.source_ref_no.label("ref_no"),
            JournalEntry.approved_by.label("approved_by"),
            JournalEntry.status.label("entry_status"),
            CounterpartyAccount.name.label("counterparty"),
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
            attachment_count_sq.label("attachments"),
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(
            CounterpartyAccount,
            LedgerEntry.counterparty_account_id == CounterpartyAccount.id,
        )
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(LedgerEntry.sub_ledger_id == sub_ledger.id)
    )

    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)
    if entry_type:
        db_type = "DR" if entry_type.upper() == "PAYMENT" else "CR"
        base_q = base_q.where(LedgerEntry.entry_type == db_type)
    if status_filter:
        base_q = base_q.where(JournalEntry.status == status_filter.upper())

    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    rows = (
        await db.execute(
            base_q.order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    entries = []
    for row in rows:
        is_dr = row.entry_type == "DR"
        running = row.running_balance or Decimal("0")
        balance_type = "DR" if running >= 0 else "CR"
        balance_amount = abs(running)

        entries.append(
            EmployeeAdvanceEntry(
                id=str(row.entry_id),
                date=row.date,
                voucherNo=row.voucher_number,
                voucherLink=None,
                entryType="PAYMENT" if is_dr else "RECEIPT",
                debit=row.amount if is_dr else None,
                credit=None if is_dr else row.amount,
                balance=balance_amount,
                balanceType=balance_type,
                narration=row.narration,
                refNo=row.ref_no,
                counterparty=row.counterparty,
                approvedBy=str(row.approved_by) if row.approved_by else None,
                attachments=row.attachments or 0,
                costCenter=row.cost_center or "Unmapped",
                customer=row.customer or "-",
                site=row.site or "Unmapped",
                state=None,
            )
        )

    return EmployeeEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP6 — Employee Advance Ledger Footer / Summary
# ──────────────────────────────────────────────────────────────────────────────
async def get_employee_advance_footer(
    db: AsyncSession,
    *,
    gl_code: str,
) -> EmployeeFooterData:
    sub_ledger = await _resolve_employee_sub_ledger(db, gl_code)

    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_credit"),
            ).where(LedgerEntry.sub_ledger_id == sub_ledger.id)
        )
    ).one()

    total_debit: Decimal = row.total_debit or Decimal("0")
    total_credit: Decimal = row.total_credit or Decimal("0")

    # Include opening balance so footer reconciles with the header opening balance row.
    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    ob_signed = Decimal("0")
    if fy:
        ob = (
            await db.execute(
                select(AccountOpeningBalance).where(
                    AccountOpeningBalance.sub_ledger_id == sub_ledger.id,
                    AccountOpeningBalance.financial_year_id == fy.id,
                )
            )
        ).scalar_one_or_none()
        if ob:
            ob_signed = ob.opening_balance if ob.balance_type == "DR" else -ob.opening_balance

    net = ob_signed + total_debit - total_credit
    closing_balance = abs(net)
    closing_type = "DR" if net >= 0 else "CR"

    return EmployeeFooterData(
        totalDebit=total_debit,
        totalCredit=total_credit,
        closingBalance=closing_balance,
        closingBalanceType=closing_type,
    )


# ──────────────────────────────────────────────────────────────────────────────
# GET /employee-advances — Employee Advance Ledger List
# ──────────────────────────────────────────────────────────────────────────────
async def list_employee_advances(
    db: AsyncSession,
    *,
    page: int,
    limit: int,
    search: str | None,
    department: str | None,
    include_inactive: bool,
    sort_by: str,   # employeeName | glCode | balance
    sort_order: str,  # asc | desc
) -> EmployeeLedgerListData:
    EmployeeEntity = aliased(Employee)

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    fy_id = fy.id if fy else -1

    debit_credit_sq = (
        select(
            LedgerEntry.sub_ledger_id.label("sub_ledger_id"),
            func.coalesce(
                func.sum(case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))),
                Decimal("0"),
            ).label("total_debit"),
            func.coalesce(
                func.sum(case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))),
                Decimal("0"),
            ).label("total_credit"),
        )
        .group_by(LedgerEntry.sub_ledger_id)
        .subquery()
    )

    ob_sq = (
        select(
            AccountOpeningBalance.sub_ledger_id.label("sub_ledger_id"),
            AccountOpeningBalance.opening_balance.label("opening_balance"),
            AccountOpeningBalance.balance_type.label("balance_type"),
        )
        .where(AccountOpeningBalance.financial_year_id == fy_id)
        .subquery()
    )

    ob_signed = case(
        (ob_sq.c.balance_type == "CR", -ob_sq.c.opening_balance),
        else_=func.coalesce(ob_sq.c.opening_balance, Decimal("0")),
    )
    net_balance = ob_signed + func.coalesce(debit_credit_sq.c.total_debit, Decimal("0")) - func.coalesce(
        debit_credit_sq.c.total_credit, Decimal("0")
    )
    employee_name = case(
        (EmployeeEntity.id.is_not(None), func.concat(EmployeeEntity.first_name, " ", EmployeeEntity.last_name)),
        else_=SubLedger.name,
    )

    query = (
        select(
            SubLedger.gl_code.label("gl_code"),
            SubLedger.name.label("sub_ledger_name"),
            SubLedger.entity_id.label("entity_id"),
            SubLedger.is_active.label("is_active"),
            EmployeeEntity.employee_code.label("employee_code"),
            EmployeeEntity.department.label("department"),
            employee_name.label("employee_name"),
            net_balance.label("net_balance"),
        )
        .select_from(SubLedger)
        .outerjoin(EmployeeEntity, cast(SubLedger.entity_id, Integer) == EmployeeEntity.id)
        .outerjoin(debit_credit_sq, debit_credit_sq.c.sub_ledger_id == SubLedger.id)
        .outerjoin(ob_sq, ob_sq.c.sub_ledger_id == SubLedger.id)
        .where(SubLedger.entity_type == "EMPLOYEE")
    )

    if not include_inactive:
        query = query.where(SubLedger.is_active.is_(True))

    if search:
        pattern = f"%{search}%"
        query = query.where(
            or_(
                SubLedger.gl_code.ilike(pattern),
                SubLedger.name.ilike(pattern),
                EmployeeEntity.first_name.ilike(pattern),
                EmployeeEntity.last_name.ilike(pattern),
                EmployeeEntity.employee_code.ilike(pattern),
            )
        )

    if department:
        query = query.where(EmployeeEntity.department == department)

    total: int = await db.scalar(select(func.count()).select_from(query.subquery())) or 0

    sort_columns = {
        "employeeName": employee_name,
        "glCode": SubLedger.gl_code,
        "balance": net_balance,
    }
    order_col = sort_columns.get(sort_by, employee_name)
    query = query.order_by(order_col.desc() if sort_order == "desc" else order_col.asc())

    rows = (await db.execute(query.offset((page - 1) * limit).limit(limit))).all()

    items = []
    for row in rows:
        net = row.net_balance or Decimal("0")
        items.append(
            EmployeeLedgerListItem(
                glCode=row.gl_code,
                employeeId=row.employee_code or row.entity_id,
                employeeName=row.employee_name,
                department=row.department,
                closingBalance=abs(net),
                closingBalanceType="DR" if net >= 0 else "CR",
                isActive=row.is_active,
            )
        )

    return EmployeeLedgerListData(
        items=items,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


# ──────────────────────────────────────────────────────────────────────────────
# Bank Ledger — shared helpers
# ──────────────────────────────────────────────────────────────────────────────
_BANK_GL_PATTERN = re.compile(r"^A3004.+$", re.IGNORECASE)

_UNCATEGORIZED = "UNCATEGORIZED_LEDGER_ERROR"


async def _resolve_bank_account(
    db: AsyncSession, gl_code: str
) -> tuple[Account, AcmBank]:
    if not _BANK_GL_PATTERN.match(gl_code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_BANK_GL_CODE",
                "message": (
                    "glCode must be within the bank A3004XXX range. "
                    "Code must start with 'A3004' followed by at least one character "
                    "(e.g. A3004001001)."
                ),
                "glCode": gl_code,
            },
        )

    account = (
        await db.execute(select(Account).where(Account.gl_code == gl_code))
    ).scalar_one_or_none()
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{gl_code}' does not exist.",
                "glCode": gl_code,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": (
                    f"'{gl_code}' is a folder/group account. "
                    "Only postable leaf accounts accept bank transactions."
                ),
                "glCode": gl_code,
            },
        )

    bank = (
        await db.execute(select(AcmBank).where(AcmBank.gl_code == gl_code))
    ).scalar_one_or_none()
    if bank is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "BANK_MASTER_NOT_FOUND",
                "message": (
                    f"No bank master record found for GL code '{gl_code}'. "
                    "Register this account in the Bank Master before accessing its ledger."
                ),
                "glCode": gl_code,
            },
        )

    return account, bank


async def _get_bank_opening_balance(
    db: AsyncSession, account_id: int
) -> tuple[Decimal, str]:
    """Return (amount, balance_type) for the active FY, defaulting to (0, 'DR')."""
    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    if not fy:
        return Decimal("0.00"), "DR"

    ob = (
        await db.execute(
            select(AccountOpeningBalance).where(
                AccountOpeningBalance.account_id == account_id,
                AccountOpeningBalance.sub_ledger_id.is_(None),
                AccountOpeningBalance.financial_year_id == fy.id,
            )
        )
    ).scalar_one_or_none()
    if ob:
        return ob.opening_balance, ob.balance_type
    return Decimal("0.00"), "DR"


# ──────────────────────────────────────────────────────────────────────────────
# EP7 — Bank Ledger Header
# ──────────────────────────────────────────────────────────────────────────────
async def get_bank_header(
    db: AsyncSession,
    *,
    gl_code: str,
) -> BankHeaderData:
    account, bank = await _resolve_bank_account(db, gl_code)

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    fy_name = fy.name if fy else "N/A"

    ob_amount, _ = await _get_bank_opening_balance(db, account.id)

    return BankHeaderData(
        glAccountCode=account.gl_code,
        accountName=account.name,
        bankName=bank.bank_name,
        accountNumber=bank.account_number,
        ifscCode=bank.ifsc_code,
        branch=bank.branch,
        accountType=bank.account_type,
        financialYear=fy_name,
        openingBalance=ob_amount,
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP8 — Bank Ledger Data Grid (Paginated)
# ──────────────────────────────────────────────────────────────────────────────
async def get_bank_entries(
    db: AsyncSession,
    *,
    gl_code: str,
    page: int,
    limit: int,
    from_date: date | None,
    to_date: date | None,
    status_filter: str | None,
) -> BankEntriesData:
    _validate_date_range(from_date, to_date)
    account, _ = await _resolve_bank_account(db, gl_code)

    ob_amount, ob_type = await _get_bank_opening_balance(db, account.id)
    # Signed OB: positive = DR (bank asset grows), negative = CR
    ob_signed = ob_amount if ob_type.startswith("D") else -ob_amount

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()

    CounterpartyAccount = aliased(Account)
    CustomerSL = aliased(SubLedger)

    attachment_count_sq = (
        select(func.count(JournalAttachment.id))
        .where(JournalAttachment.journal_entry_id == LedgerEntry.journal_entry_id)
        .correlate(LedgerEntry)
        .scalar_subquery()
    )

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type.label("entry_type"),
            LedgerEntry.amount.label("amount"),
            LedgerEntry.running_balance.label("running_balance"),
            LedgerEntry.status.label("ledger_status"),
            LedgerEntry.state.label("state"),
            LedgerEntry.date.label("date"),
            JournalEntry.voucher_number.label("voucher_number"),
            JournalEntry.narration.label("narration"),
            JournalEntry.ref_no.label("ref_no"),
            JournalEntry.approved_by.label("approved_by"),
            JournalEntry.status.label("journal_status"),
            CounterpartyAccount.name.label("counterparty"),
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
            attachment_count_sq.label("attachments"),
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        # EC-1: outerjoin — missing counterparty falls back to _UNCATEGORIZED below
        .outerjoin(CounterpartyAccount, LedgerEntry.counterparty_account_id == CounterpartyAccount.id)
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(LedgerEntry.account_id == account.id)
    )

    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)
    if status_filter:
        base_q = base_q.where(LedgerEntry.status == status_filter.upper())

    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    # Page 1 reserves one slot for the synthetic OB row, so fetch limit-1 actual rows.
    actual_limit = (limit - 1) if page == 1 else limit
    actual_offset = (page - 1) * limit if page > 1 else 0

    rows = (
        await db.execute(
            base_q.order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset(actual_offset)
            .limit(actual_limit)
        )
    ).all()

    entries: list[BankLedgerEntry] = []

    # Synthetic opening-balance row on page 1
    if page == 1 and fy:
        entries.append(
            BankLedgerEntry(
                id="opening-balance-sys",
                date=fy.start_date,
                voucherNo=f"OB-{fy.start_date.year}",
                voucherLink=None,
                entryType="RECEIPT",
                debit=ob_amount if ob_type.startswith("D") else None,
                credit=ob_amount if ob_type.startswith("C") else None,
                balance=ob_amount,
                narration=f"Opening Balance B/F FY {fy.name}",
                refNo="-",
                counterparty="-",
                approvedBy="System",
                status="POSTED",
                costCenter="Head Office",
                customer="-",
                site="-",
                state="-",
            )
        )

    for row in rows:
        is_dr = row.entry_type == "DR"
        # Displayed running balance = OB offset + stored running_balance
        displayed = ob_signed + (row.running_balance or Decimal("0"))
        balance_amount = abs(displayed)

        entries.append(
            BankLedgerEntry(
                id=str(row.entry_id),
                date=row.date,
                voucherNo=row.voucher_number,
                voucherLink=None,
                entryType="RECEIPT" if is_dr else "PAYMENT",
                debit=row.amount if is_dr else None,
                credit=None if is_dr else row.amount,
                balance=balance_amount,
                narration=row.narration,
                # EC-1: orphan transaction — counterparty account was deleted/missing
                counterparty=row.counterparty or _UNCATEGORIZED,
                refNo=row.ref_no or "-",
                approvedBy=str(row.approved_by) if row.approved_by else "-",
                status=row.ledger_status or "POSTED",
                costCenter=row.cost_center or "Unmapped",
                customer=row.customer or "-",
                site=row.site or "-",
                state=row.state or "-",
            )
        )

    return BankEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP9 — Bank Ledger Footer / Summary
# ──────────────────────────────────────────────────────────────────────────────
async def get_bank_footer(
    db: AsyncSession,
    *,
    gl_code: str,
) -> BankFooterData:
    account, _ = await _resolve_bank_account(db, gl_code)

    ob_amount, ob_type = await _get_bank_opening_balance(db, account.id)

    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_credit"),
            ).where(LedgerEntry.account_id == account.id)
        )
    ).one()

    ledger_dr: Decimal = row.total_debit or Decimal("0")
    ledger_cr: Decimal = row.total_credit or Decimal("0")

    # Include OB in the appropriate side so the footer matches the entries grid totals
    total_debit = ledger_dr + (ob_amount if ob_type.startswith("D") else Decimal("0"))
    total_credit = ledger_cr + (ob_amount if ob_type.startswith("C") else Decimal("0"))
    closing_balance = abs(total_debit - total_credit)

    return BankFooterData(
        totalDebit=total_debit,
        totalCredit=total_credit,
        closingBalance=closing_balance,
    )


# ──────────────────────────────────────────────────────────────────────────────
# TDS Receivable Ledger (A3006XXX) — shared helpers
# ──────────────────────────────────────────────────────────────────────────────

_TDS_GL_PATTERN = re.compile(r"^A3006.+$", re.IGNORECASE)


def _date_to_quarter(d: date) -> str:
    """Map a calendar date to the Indian fiscal-year quarter string Q1–Q4.

    Q1 = Apr–Jun, Q2 = Jul–Sep, Q3 = Oct–Dec, Q4 = Jan–Mar.
    """
    m = d.month
    if 4 <= m <= 6:
        return "Q1"
    if 7 <= m <= 9:
        return "Q2"
    if 10 <= m <= 12:
        return "Q3"
    return "Q4"


async def _resolve_tds_account(db: AsyncSession, gl_code: str) -> Account:
    """Validate gl_code is within the A3006XXX range and return the leaf Account."""
    if gl_code.upper() == "A3006":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "GL_FOLDER_NOT_ALLOWED",
                "message": (
                    "A3006 is a folder account and cannot be used as a TDS receivable ledger. "
                    "Provide a postable leaf code within the A3006XXX range (e.g. A3006001)."
                ),
                "glCode": gl_code,
            },
        )
    if not _TDS_GL_PATTERN.match(gl_code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_TDS_GL_CODE",
                "message": (
                    "glCode must be within the TDS receivable A3006XXX range. "
                    "Code must start with 'A3006' followed by at least one character "
                    "(e.g. A3006001)."
                ),
                "glCode": gl_code,
            },
        )

    account = (
        await db.execute(select(Account).where(Account.gl_code == gl_code))
    ).scalar_one_or_none()
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{gl_code}' does not exist.",
                "glCode": gl_code,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": (
                    f"'{gl_code}' is a folder/group account. "
                    "Only postable leaf accounts accept TDS receivable postings."
                ),
                "glCode": gl_code,
            },
        )
    if account.nature != "ASSET":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_ASSET",
                "message": (
                    f"'{gl_code}' has nature='{account.nature}'. "
                    "TDS receivable requires an ASSET-nature GL account."
                ),
                "glCode": gl_code,
            },
        )

    return account


# ──────────────────────────────────────────────────────────────────────────────
# EP 6.2 — TDS Receivable Header
# ──────────────────────────────────────────────────────────────────────────────
async def get_tds_header(
    db: AsyncSession,
    *,
    gl_code: str,
) -> TdsReceivableHeaderData:
    account = await _resolve_tds_account(db, gl_code)

    # Parent account gl_code (A3006 for A3006001)
    parent_code = "A3006"
    if account.parent_id is not None:
        parent = (
            await db.execute(select(Account).where(Account.id == account.parent_id))
        ).scalar_one_or_none()
        if parent:
            parent_code = parent.gl_code

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    fy_name = fy.name if fy else "N/A"

    ob_amount = Decimal("0.00")
    if fy:
        ob = (
            await db.execute(
                select(AccountOpeningBalance).where(
                    AccountOpeningBalance.account_id == account.id,
                    AccountOpeningBalance.sub_ledger_id.is_(None),
                    AccountOpeningBalance.financial_year_id == fy.id,
                )
            )
        ).scalar_one_or_none()
        if ob:
            ob_amount = ob.opening_balance

    return TdsReceivableHeaderData(
        glCode=account.gl_code,
        ledgerName=account.name,
        parentAccount=parent_code,
        category="Current Asset",
        financialYear=fy_name,
        openingBalance=ob_amount,
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 6.3 — TDS Receivable Data Grid (Paginated)
# ──────────────────────────────────────────────────────────────────────────────
async def get_tds_entries(
    db: AsyncSession,
    *,
    gl_code: str,
    page: int,
    limit: int,
    from_date: date | None,
    to_date: date | None,
    quarter: int | None,
) -> TdsReceivableEntriesData:
    _validate_date_range(from_date, to_date)

    if quarter is not None and quarter not in (1, 2, 3, 4):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_QUARTER",
                "message": "quarter must be 1, 2, 3, or 4.",
                "quarter": quarter,
            },
        )

    account = await _resolve_tds_account(db, gl_code)

    base_q = (
        select(
            TdsReceivableEntry.id.label("tds_id"),
            TdsReceivableEntry.client_name.label("client_name"),
            TdsReceivableEntry.client_tan.label("client_tan"),
            TdsReceivableEntry.client_pan.label("client_pan"),
            TdsReceivableEntry.section.label("section"),
            TdsReceivableEntry.gross_amount.label("gross_amount"),
            LedgerEntry.date.label("date"),
            LedgerEntry.entry_type.label("entry_type"),
            LedgerEntry.amount.label("amount"),
            LedgerEntry.running_balance.label("running_balance"),
            JournalEntry.narration.label("particulars"),
            JournalEntry.voucher_number.label("voucher_number"),
        )
        .join(LedgerEntry, TdsReceivableEntry.ledger_entry_id == LedgerEntry.id)
        .join(JournalEntry, TdsReceivableEntry.journal_entry_id == JournalEntry.id)
        .where(TdsReceivableEntry.account_id == account.id)
    )

    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)

    # Quarter filter: map to the months that fall in each Indian FY quarter.
    if quarter is not None:
        _QUARTER_MONTHS: dict[int, tuple[int, ...]] = {
            1: (4, 5, 6),
            2: (7, 8, 9),
            3: (10, 11, 12),
            4: (1, 2, 3),
        }
        months = _QUARTER_MONTHS[quarter]
        base_q = base_q.where(func.extract("month", LedgerEntry.date).in_(months))

    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    rows = (
        await db.execute(
            base_q
            .order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    entries = [
        TdsLedgerEntry(
            id=str(row.tds_id),
            date=row.date,
            particulars=row.particulars,
            clientName=row.client_name,
            clientTAN=row.client_tan,
            clientPAN=row.client_pan,
            section=row.section,
            voucherNo=row.voucher_number,
            voucherLink=None,
            quarter=_date_to_quarter(row.date),
            grossAmount=row.gross_amount or Decimal("0"),
            tdsDebit=row.amount if row.entry_type == "DR" else Decimal("0"),
            credit=Decimal("0") if row.entry_type == "DR" else row.amount,
            runningBalance=row.running_balance or Decimal("0"),
        )
        for row in rows
    ]

    return TdsReceivableEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 6.4 — TDS Receivable Footer / Summary
# ──────────────────────────────────────────────────────────────────────────────
async def get_tds_footer(
    db: AsyncSession,
    *,
    gl_code: str,
) -> TdsReceivableFooterData:
    account = await _resolve_tds_account(db, gl_code)

    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(TdsReceivableEntry.gross_amount),
                    Decimal("0"),
                ).label("total_gross"),
                func.coalesce(
                    func.sum(
                        case(
                            (LedgerEntry.entry_type == "DR", LedgerEntry.amount),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("total_tds_debit"),
                func.coalesce(
                    func.sum(
                        case(
                            (LedgerEntry.entry_type == "CR", LedgerEntry.amount),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("total_credit"),
            )
            .join(LedgerEntry, TdsReceivableEntry.ledger_entry_id == LedgerEntry.id)
            .where(TdsReceivableEntry.account_id == account.id)
        )
    ).one()

    total_gross: Decimal = row.total_gross or Decimal("0")
    total_tds: Decimal = row.total_tds_debit or Decimal("0")
    total_credit: Decimal = row.total_credit or Decimal("0")
    closing_balance = total_tds - total_credit

    return TdsReceivableFooterData(
        totalGrossAmount=total_gross,
        totalTdsDebit=total_tds,
        totalCredit=total_credit,
        closingRunningBalance=closing_balance,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Prepaid Ledger — shared helpers
# ──────────────────────────────────────────────────────────────────────────────
_PREPAID_REJECT_FA = re.compile(r"^A1", re.IGNORECASE)
_PREPAID_REJECT_BANK = re.compile(r"^A3004", re.IGNORECASE)
_PREPAID_AMORT_MODULE = "PREPAID_AMORTIZATION"

_VOUCHER_TYPE_LABEL: dict[str, str] = {
    "PURCHASE_VOUCHER": "Purchase",
    "JOURNAL_VOUCHER": "JV",
}


def _format_period_covered(period_start: date, period_end: date) -> str:
    return f"{period_start.strftime('%b %Y')} - {period_end.strftime('%b %Y')}"


async def _resolve_prepaid_account(db: AsyncSession, gl_code: str) -> Account:
    """Validate gl_code for prepaid ledger: leaf ASSET account, not FA or Bank range."""
    if _PREPAID_REJECT_FA.match(gl_code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "USE_FIXED_ASSET_ENDPOINT",
                "message": (
                    f"'{gl_code}' is a fixed-asset account (A1XXX range). "
                    "Use /fixed-assets/{glCode}/entries instead."
                ),
                "glCode": gl_code,
            },
        )
    if _PREPAID_REJECT_BANK.match(gl_code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "USE_BANK_ENDPOINT",
                "message": (
                    f"'{gl_code}' is a bank account (A3004XXX range). "
                    "Use /bank/{glCode}/entries instead."
                ),
                "glCode": gl_code,
            },
        )

    account = (
        await db.execute(select(Account).where(Account.gl_code == gl_code))
    ).scalar_one_or_none()
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{gl_code}' does not exist.",
                "glCode": gl_code,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": (
                    f"'{gl_code}' is a folder/group account. "
                    "Only postable leaf accounts can have prepaid expense entries."
                ),
                "glCode": gl_code,
            },
        )
    if account.nature != "ASSET":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_ASSET",
                "message": (
                    f"'{gl_code}' has nature='{account.nature}'. "
                    "Prepaid expense ledger requires an ASSET-nature GL account."
                ),
                "glCode": gl_code,
            },
        )
    return account


async def _check_accounting_period_open(db: AsyncSession, target_date: date) -> None:
    """Raise 400 CLOSED_ACCOUNTING_PERIOD if target_date falls in a closed FY (EC-3)."""
    fy = (
        await db.execute(
            select(FinancialYear).where(
                FinancialYear.start_date <= target_date,
                FinancialYear.end_date >= target_date,
            )
        )
    ).scalar_one_or_none()

    if fy is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "NO_FINANCIAL_YEAR",
                "message": (
                    f"No financial year found covering {target_date}. "
                    "Ensure a financial year is configured for this date."
                ),
                "jvDate": str(target_date),
            },
        )
    if fy.is_closed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "CLOSED_ACCOUNTING_PERIOD",
                "message": (
                    f"Financial year '{fy.name}' ({fy.start_date} to {fy.end_date}) "
                    "is closed. JVs cannot be backdated into a closed period."
                ),
                "financialYear": fy.name,
                "closedPeriod": f"{fy.start_date} to {fy.end_date}",
                "jvDate": str(target_date),
            },
        )


# ──────────────────────────────────────────────────────────────────────────────
# Prepaid Validate Amortization (EC-1 over-amortization + EC-3 closed period)
# ──────────────────────────────────────────────────────────────────────────────
async def validate_prepaid_amortization(
    db: AsyncSession,
    *,
    gl_code: str,
    credit_amount: Decimal,
    jv_date: date | None,
) -> dict:
    account = await _resolve_prepaid_account(db, gl_code)

    # EC-3: closed period must be checked before balance arithmetic
    if jv_date is not None:
        await _check_accounting_period_open(db, jv_date)

    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(
                        case(
                            (LedgerEntry.entry_type == "DR", LedgerEntry.amount),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(
                        case(
                            (LedgerEntry.entry_type == "CR", LedgerEntry.amount),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("total_credit"),
            ).where(LedgerEntry.account_id == account.id)
        )
    ).one()

    total_debit: Decimal = row.total_debit or Decimal("0")
    total_credit: Decimal = row.total_credit or Decimal("0")
    remaining = total_debit - total_credit

    if remaining <= Decimal("0"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "NO_OUTSTANDING_PREPAID",
                "message": (
                    "This prepaid account has no remaining balance to amortize. "
                    "All purchases are fully amortized."
                ),
                "glCode": gl_code,
                "remainingBalance": str(remaining),
            },
        )

    # EC-1: hard block — credit must not push cumulative amortization past purchase amount
    if credit_amount > remaining:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "OVER_AMORTIZATION",
                "message": (
                    f"Proposed amortization credit {credit_amount} exceeds the remaining "
                    f"prepaid balance of {remaining}. "
                    "Credit must not exceed the outstanding DR balance."
                ),
                "glCode": gl_code,
                "proposedCredit": str(credit_amount),
                "remainingBalance": str(remaining),
            },
        )

    return {
        "valid": True,
        "remainingBalance": str(remaining),
        "message": "Amortization amount is within the remaining prepaid balance.",
    }


# ──────────────────────────────────────────────────────────────────────────────
# EP 5.3 — Prepaid Ledger Data Grid (Paginated)
# ──────────────────────────────────────────────────────────────────────────────
async def get_prepaid_entries(
    db: AsyncSession,
    *,
    gl_code: str,
    page: int,
    limit: int,
    from_date: date | None,
    to_date: date | None,
    voucher_type_filter: str | None,
    vendor_id: int | None,
) -> PrepaidEntriesData:
    _validate_date_range(from_date, to_date)
    account = await _resolve_prepaid_account(db, gl_code)

    VendorSL = aliased(SubLedger)
    CounterpartyAccount = aliased(Account)
    CustomerSL = aliased(SubLedger)

    # Purchase rows: join directly via PrepaidExpense.journal_entry_id.
    # Amortization JV rows: join via invoice_no = source_ref_no when the
    # amortization engine tags the JE with source_module=PREPAID_AMORTIZATION.
    pe_join_cond = or_(
        PrepaidExpense.journal_entry_id == LedgerEntry.journal_entry_id,
        and_(
            JournalEntry.source_module == _PREPAID_AMORT_MODULE,
            PrepaidExpense.invoice_no == JournalEntry.source_ref_no,
            PrepaidExpense.account_id == account.id,
        ),
    )

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type.label("entry_type"),
            LedgerEntry.amount.label("amount"),
            LedgerEntry.date.label("date"),
            LedgerEntry.state.label("le_state"),
            JournalEntry.voucher_number.label("voucher_number"),
            JournalEntry.voucher_type.label("voucher_type"),
            JournalEntry.narration.label("narration"),
            JournalEntry.approved_by.label("approved_by"),
            PrepaidExpense.invoice_no.label("invoice_no"),
            PrepaidExpense.invoice_url.label("invoice_url"),
            PrepaidExpense.vendor_name.label("pe_vendor_name"),
            PrepaidExpense.prepaid_amount.label("prepaid_amount"),
            PrepaidExpense.period_start.label("period_start"),
            PrepaidExpense.period_end.label("period_end"),
            PrepaidExpense.months.label("months"),
            PrepaidExpense.monthly_amort.label("monthly_amort"),
            PrepaidExpense.state.label("pe_state"),
            VendorSL.name.label("vendor_sl_name"),
            CounterpartyAccount.gl_code.label("counterparty_gl"),
            CounterpartyAccount.name.label("counterparty_name"),
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(PrepaidExpense, pe_join_cond)
        .outerjoin(VendorSL, PrepaidExpense.vendor_id == VendorSL.id)
        .outerjoin(
            CounterpartyAccount,
            LedgerEntry.counterparty_account_id == CounterpartyAccount.id,
        )
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(
            LedgerEntry.account_id == account.id,
            # Surface only purchase vouchers and amortization JVs; exclude
            # unrelated JVs that might also touch this account.
            or_(
                JournalEntry.voucher_type == "PURCHASE_VOUCHER",
                and_(
                    JournalEntry.voucher_type == "JOURNAL_VOUCHER",
                    JournalEntry.source_module == _PREPAID_AMORT_MODULE,
                ),
            ),
        )
    )

    # ── Filters ──────────────────────────────────────────────────────────────
    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)
    if voucher_type_filter:
        if voucher_type_filter.lower() == "purchase":
            base_q = base_q.where(JournalEntry.voucher_type == "PURCHASE_VOUCHER")
        else:
            base_q = base_q.where(JournalEntry.voucher_type == "JOURNAL_VOUCHER")
    if vendor_id is not None:
        base_q = base_q.where(PrepaidExpense.vendor_id == vendor_id)

    # ── Count ────────────────────────────────────────────────────────────────
    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    # ── Paginate ─────────────────────────────────────────────────────────────
    rows = (
        await db.execute(
            base_q
            .order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    entries: list[PrepaidLedgerEntry] = []
    for row in rows:
        is_dr = row.entry_type == "DR"
        voucher_label = _VOUCHER_TYPE_LABEL.get(row.voucher_type, row.voucher_type)

        counterparty: str | None = None
        if row.counterparty_gl and row.counterparty_name:
            counterparty = f"{row.counterparty_gl} - {row.counterparty_name}"

        # EC-2: fall back to cached vendor_name if sub-ledger was deactivated/deleted
        vendor = row.vendor_sl_name or row.pe_vendor_name or None

        state = row.le_state or row.pe_state or None

        period = (
            _format_period_covered(row.period_start, row.period_end)
            if row.period_start and row.period_end
            else "-"
        )

        entries.append(
            PrepaidLedgerEntry(
                id=str(row.entry_id),
                date=row.date,
                voucherType=voucher_label,
                debit=row.amount if is_dr else None,
                credit=None if is_dr else row.amount,
                invoiceNo=row.invoice_no,
                invoiceLink=row.invoice_url,  # EC-2: None → null, no crash frame
                description=row.narration,
                vendor=vendor,
                prepaidAmount=row.prepaid_amount or Decimal("0"),
                periodCovered=period,
                months=row.months or 0,
                monthlyAmort=row.monthly_amort or Decimal("0"),
                counterparty=counterparty,
                customer=row.customer or "-",
                site=row.site or "-",
                state=state,
                costCenter=row.cost_center or "-",
                approvedBy=str(row.approved_by) if row.approved_by else None,
            )
        )

    return PrepaidEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 5.4 — Prepaid Ledger Footer / Summary
# ──────────────────────────────────────────────────────────────────────────────
async def get_prepaid_footer(
    db: AsyncSession,
    *,
    gl_code: str,
) -> PrepaidFooterData:
    account = await _resolve_prepaid_account(db, gl_code)

    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(
                        case(
                            (LedgerEntry.entry_type == "DR", LedgerEntry.amount),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(
                        case(
                            (LedgerEntry.entry_type == "CR", LedgerEntry.amount),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("total_credit"),
            ).where(LedgerEntry.account_id == account.id)
        )
    ).one()

    total_debit: Decimal = row.total_debit or Decimal("0")
    total_credit: Decimal = row.total_credit or Decimal("0")
    remaining = total_debit - total_credit

    return PrepaidFooterData(
        totalDebit=total_debit,
        totalCredit=total_credit,
        # EC-1 enforces CR ≤ DR at post time; guard here is defensive only
        remainingAssetBalance=max(remaining, Decimal("0")),
    )


# ──────────────────────────────────────────────────────────────────────────────
# Sundry Debtors (A3003XXX) — shared helpers
# ──────────────────────────────────────────────────────────────────────────────

# Human-readable label for each voucher type shown in the entry grid.
_DEBTOR_ENTRY_TYPE: dict[str, str] = {
    "SALES_VOUCHER":    "Sales Invoice",
    "RECEIPT_VOUCHER":  "Receipt Entry",
    "JOURNAL_VOUCHER":  "Journal Entry",
    "PAYMENT_VOUCHER":  "Payment Entry",
    "PURCHASE_VOUCHER": "Purchase Entry",
}


async def _resolve_client_sub_ledger(
    db: AsyncSession,
    client_code: str,
) -> tuple[SubLedger, Account]:
    """Look up a CLIENT sub-ledger by its gl_code and return it with its parent account."""
    sl = (
        await db.execute(
            select(SubLedger).where(
                SubLedger.gl_code == client_code,
                SubLedger.entity_type == "CLIENT",
            )
        )
    ).scalar_one_or_none()

    if sl is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "CLIENT_NOT_FOUND",
                "message": f"No CLIENT sub-ledger found for code '{client_code}'.",
                "clientCode": client_code,
            },
        )

    account = (
        await db.execute(select(Account).where(Account.id == sl.account_id))
    ).scalar_one_or_none()

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "ACCOUNT_NOT_FOUND",
                "message": f"Parent GL account for client '{client_code}' does not exist.",
                "clientCode": client_code,
            },
        )

    return sl, account


async def _get_debtor_opening_balance(
    db: AsyncSession,
    account_id: int,
    sub_ledger_id: int,
) -> tuple[Decimal, str]:
    """Return (opening_balance_amount, balance_type) for the active FY.

    balance_type is 'DEBIT' or 'CREDIT'. Falls back to (0, 'DEBIT') when no record exists.
    """
    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()

    if fy is None:
        return Decimal("0.00"), "DEBIT"

    ob = (
        await db.execute(
            select(AccountOpeningBalance).where(
                AccountOpeningBalance.account_id == account_id,
                AccountOpeningBalance.sub_ledger_id == sub_ledger_id,
                AccountOpeningBalance.financial_year_id == fy.id,
            )
        )
    ).scalar_one_or_none()

    if ob:
        return ob.opening_balance, ob.balance_type
    return Decimal("0.00"), "DEBIT"


# ──────────────────────────────────────────────────────────────────────────────
# EP 7.2 — Sundry Debtor Header
# ──────────────────────────────────────────────────────────────────────────────
async def get_sundry_debtor_header(
    db: AsyncSession,
    *,
    client_code: str,
) -> SundryDebtorHeaderData:
    sl, account = await _resolve_client_sub_ledger(db, client_code)

    # Client profile is optional — the sub-ledger works without it
    client = (
        await db.execute(select(Client).where(Client.sub_ledger_id == sl.id))
    ).scalar_one_or_none()

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()

    ob_amount, ob_type = await _get_debtor_opening_balance(db, account.id, sl.id)

    # Aggregate all posted ledger entries for this client sub-ledger
    agg = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_dr"),
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_cr"),
            ).where(
                LedgerEntry.account_id == account.id,
                LedgerEntry.sub_ledger_id == sl.id,
            )
        )
    ).one()

    ob_signed = ob_amount if ob_type == "DEBIT" else -ob_amount
    net = ob_signed + (agg.total_dr or Decimal("0")) - (agg.total_cr or Decimal("0"))
    current_outstanding = abs(net)
    balance_type = "Debit Balance" if net >= 0 else "Credit Balance"

    ob_date_str = fy.start_date.strftime("%d %b %Y") if fy else "N/A"

    return SundryDebtorHeaderData(
        clientCode=sl.gl_code,
        clientName=sl.name,
        glAccountCode=account.gl_code,
        accountName=account.name,
        gstin=client.gstin if client else None,
        pan=client.pan if client else None,
        paymentTerms=client.payment_terms if client else None,
        creditLimit=client.credit_limit if client else None,
        contactPerson=client.contact_person if client else None,
        phone=client.phone if client else None,
        email=client.email if client else None,
        openingBalanceDate=ob_date_str,
        openingBalance=ob_amount,
        currentOutstanding=current_outstanding,
        balanceType=balance_type,
        addressLocation=client.address_location if client else None,
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 7.3 — Sundry Debtor Data Grid (Paginated)
# ──────────────────────────────────────────────────────────────────────────────
async def get_sundry_debtor_entries(
    db: AsyncSession,
    *,
    client_code: str,
    page: int,
    limit: int,
    from_date: date | None,
    to_date: date | None,
    entry_type_filter: str | None,
    search_term: str | None,
) -> SundryDebtorEntriesData:
    _validate_date_range(from_date, to_date)
    sl, account = await _resolve_client_sub_ledger(db, client_code)

    ob_amount, ob_type = await _get_debtor_opening_balance(db, account.id, sl.id)
    ob_signed = ob_amount if ob_type == "DEBIT" else -ob_amount

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()

    # Subquery: first attachment URL for the journal entry (null when no files — EC-2)
    attachment_url_sq = (
        select(JournalAttachment.file_url)
        .where(JournalAttachment.journal_entry_id == LedgerEntry.journal_entry_id)
        .order_by(JournalAttachment.id.asc())
        .limit(1)
        .correlate(LedgerEntry)
        .scalar_subquery()
    )

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type.label("entry_type"),
            LedgerEntry.amount.label("amount"),
            LedgerEntry.running_balance.label("running_balance"),
            LedgerEntry.state.label("state"),
            LedgerEntry.date.label("date"),
            JournalEntry.voucher_number.label("voucher_number"),
            JournalEntry.voucher_type.label("voucher_type"),
            JournalEntry.narration.label("narration"),
            JournalEntry.ref_no.label("ref_no"),
            JournalEntry.approved_by.label("approved_by"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
            attachment_url_sq.label("attachment_url"),
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(
            LedgerEntry.account_id == account.id,
            LedgerEntry.sub_ledger_id == sl.id,
        )
    )

    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)

    # entryType filter maps display label back to DB voucher_type
    _LABEL_TO_VOUCHER = {v: k for k, v in _DEBTOR_ENTRY_TYPE.items()}
    if entry_type_filter and entry_type_filter in _LABEL_TO_VOUCHER:
        base_q = base_q.where(JournalEntry.voucher_type == _LABEL_TO_VOUCHER[entry_type_filter])

    # searchTerm: wildcard across voucher number, narration, ref_no
    if search_term:
        pattern = f"%{search_term}%"
        base_q = base_q.where(
            or_(
                JournalEntry.voucher_number.ilike(pattern),
                JournalEntry.narration.ilike(pattern),
                JournalEntry.ref_no.ilike(pattern),
            )
        )

    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    offset = (page - 1) * limit
    rows = (
        await db.execute(
            base_q.order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset(offset)
            .limit(limit)
        )
    ).all()

    entries: list[SundryDebtorEntry] = []

    # Synthetic opening-balance row on page 1
    if page == 1 and fy:
        entries.append(
            SundryDebtorEntry(
                id="opening-balance-sys",
                date=fy.start_date,
                voucherNo=f"OB-{fy.start_date.year}",
                voucherLink=None,
                entryType="Opening Balance",
                debit=ob_amount if ob_type == "DEBIT" else None,
                credit=ob_amount if ob_type == "CREDIT" else None,
                balance=ob_amount,
                narration=f"Opening Balance B/F FY {fy.name}",
                refNo="-",
                costCenter="Head Office",
                site="-",
                state="-",
                approvedBy="System",
                attachmentBundleUrl=None,
            )
        )

    for row in rows:
        is_dr = row.entry_type == "DR"
        displayed = ob_signed + (row.running_balance or Decimal("0"))

        entries.append(
            SundryDebtorEntry(
                id=str(row.entry_id),
                date=row.date,
                voucherNo=row.voucher_number,
                voucherLink=None,
                entryType=_DEBTOR_ENTRY_TYPE.get(row.voucher_type, row.voucher_type),
                debit=row.amount if is_dr else None,
                credit=None if is_dr else row.amount,
                balance=abs(displayed),
                narration=row.narration,
                # Strictly maps the NEFT / UTR number from the banking engine (EC: receipts only)
                refNo=row.ref_no or "-",
                costCenter=row.cost_center or "Unmapped",
                site=row.site or "Unmapped",
                state=row.state or "Unmapped",
                approvedBy=str(row.approved_by) if row.approved_by else "-",
                # EC-2: null when no files so UI hides the download button
                attachmentBundleUrl=row.attachment_url,
            )
        )

    return SundryDebtorEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 7.4 — Sundry Debtor Footer / Summary
# ──────────────────────────────────────────────────────────────────────────────
async def get_sundry_debtor_footer(
    db: AsyncSession,
    *,
    client_code: str,
) -> SundryDebtorFooterData:
    sl, account = await _resolve_client_sub_ledger(db, client_code)

    ob_amount, ob_type = await _get_debtor_opening_balance(db, account.id, sl.id)

    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_credit"),
            ).where(
                LedgerEntry.account_id == account.id,
                LedgerEntry.sub_ledger_id == sl.id,
            )
        )
    ).one()

    ledger_dr: Decimal = row.total_debit or Decimal("0")
    ledger_cr: Decimal = row.total_credit or Decimal("0")

    # Include opening balance on the appropriate side so footer matches the entries grid
    total_debit = ledger_dr + (ob_amount if ob_type == "DEBIT" else Decimal("0"))
    total_credit = ledger_cr + (ob_amount if ob_type == "CREDIT" else Decimal("0"))
    closing = abs(total_debit - total_credit)

    return SundryDebtorFooterData(
        totalDebit=total_debit,
        totalCredit=total_credit,
        closingOutstandingBalance=closing,
    )


# ──────────────────────────────────────────────────────────────────────────────
# GST Input Ledger (A3007XXX) — shared helpers
# ──────────────────────────────────────────────────────────────────────────────

_GST_INPUT_GL_PATTERN = re.compile(r"^A3007.+$", re.IGNORECASE)


async def _resolve_gst_input_account(db: AsyncSession, gl_code: str) -> Account:
    """Validate that gl_code is a postable leaf within the A3007XXX GST Input range."""
    if gl_code.upper() == "A3007":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "GL_FOLDER_NOT_ALLOWED",
                "message": (
                    "A3007 is a folder account and cannot be used as a GST Input ledger. "
                    "Provide a postable leaf code within the A3007XXX range "
                    "(e.g. A300701001 for CGST, A300701002 for SGST, A300701003 for IGST)."
                ),
                "glCode": gl_code,
            },
        )
    if not _GST_INPUT_GL_PATTERN.match(gl_code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_GST_GL_CODE",
                "message": (
                    "glCode must be within the GST Input A3007XXX range. "
                    "Code must start with 'A3007' followed by at least one character "
                    "(e.g. A300701001, A300701002, A300701003)."
                ),
                "glCode": gl_code,
            },
        )

    account = (
        await db.execute(select(Account).where(Account.gl_code == gl_code))
    ).scalar_one_or_none()

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{gl_code}' does not exist.",
                "glCode": gl_code,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": (
                    f"'{gl_code}' is a folder/group account. "
                    "Only postable leaf accounts accept GST Input postings."
                ),
                "glCode": gl_code,
            },
        )
    if account.nature != "ASSET":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_ASSET",
                "message": (
                    f"'{gl_code}' has nature='{account.nature}'. "
                    "GST Input ledger requires an ASSET-nature GL account."
                ),
                "glCode": gl_code,
            },
        )

    return account


def _gst_display_status(journal_status: str, is_reversal: bool) -> str:
    """Map internal journal status to a human-readable display string."""
    if is_reversal:
        return "Reversed"
    status_map = {
        "POSTED": "Posted",
        "APPROVED": "Approved",
        "SUBMITTED": "Submitted",
        "DRAFT": "Draft",
    }
    return status_map.get(journal_status, journal_status.capitalize())


# ──────────────────────────────────────────────────────────────────────────────
# EP 8.2 — GST Input Header
# ──────────────────────────────────────────────────────────────────────────────
async def get_gst_input_header(
    db: AsyncSession,
    *,
    gl_code: str,
) -> GstInputHeaderData:
    account = await _resolve_gst_input_account(db, gl_code)

    # Resolve the parent account name (e.g. "Duties and Taxes - Asset")
    parent_name = "Duties and Taxes - Asset"
    if account.parent_id is not None:
        parent = (
            await db.execute(select(Account).where(Account.id == account.parent_id))
        ).scalar_one_or_none()
        if parent:
            parent_name = parent.name

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    fy_name = fy.name if fy else "N/A"

    ob_amount = Decimal("0.00")
    if fy:
        ob = (
            await db.execute(
                select(AccountOpeningBalance).where(
                    AccountOpeningBalance.account_id == account.id,
                    AccountOpeningBalance.sub_ledger_id.is_(None),
                    AccountOpeningBalance.financial_year_id == fy.id,
                )
            )
        ).scalar_one_or_none()
        if ob:
            ob_amount = ob.opening_balance

    return GstInputHeaderData(
        glCode=account.gl_code,
        ledgerName=account.name,
        parentAccount=parent_name,
        category="Current Asset",
        financialYear=fy_name,
        openingBalance=ob_amount,
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 8.3 — GST Input Data Grid (Paginated)
# ──────────────────────────────────────────────────────────────────────────────
async def get_gst_input_entries(
    db: AsyncSession,
    *,
    gl_code: str,
    page: int,
    limit: int,
    from_date: date | None,
    to_date: date | None,
    status_filter: str | None,
    search_term: str | None,
) -> GstInputEntriesData:
    _validate_date_range(from_date, to_date)
    account = await _resolve_gst_input_account(db, gl_code)

    CounterpartyAccount = aliased(Account)
    CustomerSL = aliased(SubLedger)

    # Correlated subquery: first attachment URL for each journal entry.
    # EC: null when no files attached — frontend hides the download button.
    attachment_url_sq = (
        select(JournalAttachment.file_url)
        .where(JournalAttachment.journal_entry_id == LedgerEntry.journal_entry_id)
        .order_by(JournalAttachment.id.asc())
        .limit(1)
        .correlate(LedgerEntry)
        .scalar_subquery()
    )

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type,
            LedgerEntry.amount,
            LedgerEntry.running_balance,
            LedgerEntry.date,
            LedgerEntry.state,
            JournalEntry.voucher_number,
            JournalEntry.narration,
            JournalEntry.ref_no,
            JournalEntry.approved_by,
            JournalEntry.status.label("journal_status"),
            JournalEntry.is_reversal,
            CounterpartyAccount.gl_code.label("counterparty_gl"),
            CounterpartyAccount.name.label("counterparty_name"),
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
            attachment_url_sq.label("attachment_url"),
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        # EC: outerjoin — if counterparty account was deleted, falls back to "Unmapped"
        .outerjoin(CounterpartyAccount, LedgerEntry.counterparty_account_id == CounterpartyAccount.id)
        # EC: outerjoin — spatial fields from Commercial module fall back to "Unmapped" when offline
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(LedgerEntry.account_id == account.id)
    )

    # ── Filters ──────────────────────────────────────────────────────────────
    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)

    if status_filter and status_filter.lower() != "all":
        if status_filter.lower() == "posted":
            base_q = base_q.where(JournalEntry.status == "POSTED")
        elif status_filter.lower() == "draft":
            base_q = base_q.where(
                JournalEntry.status.in_(["DRAFT", "SUBMITTED", "APPROVED"])
            )

    # searchTerm: wildcard across voucher number and counterparty name
    if search_term:
        pattern = f"%{search_term}%"
        base_q = base_q.where(
            or_(
                JournalEntry.voucher_number.ilike(pattern),
                CounterpartyAccount.name.ilike(pattern),
            )
        )

    # ── Count ────────────────────────────────────────────────────────────────
    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    # ── Paginate ─────────────────────────────────────────────────────────────
    rows = (
        await db.execute(
            base_q
            .order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    entries: list[GstInputEntry] = []
    for row in rows:
        is_dr = row.entry_type == "DR"

        # Build counterparty string; fall back to "Unmapped" if the account link is broken
        counterparty = "Unmapped"
        if row.counterparty_gl and row.counterparty_name:
            counterparty = f"{row.counterparty_gl} - {row.counterparty_name}"

        entries.append(
            GstInputEntry(
                id=str(row.entry_id),
                date=row.date,
                voucherNo=row.voucher_number,
                voucherLink=None,
                description=row.narration,
                debit=row.amount if is_dr else None,
                credit=None if is_dr else row.amount,
                balance=row.running_balance or Decimal("0"),
                counterparty=counterparty,
                # EC: Ref No Forgiveness — null/empty is valid for GST Input
                refNo=row.ref_no or None,
                # EC: Missing Commercial Bridges — spatial fields fall back to "Unmapped"
                costCenter=row.cost_center or "Unmapped",
                customer=row.customer or "Unmapped",
                site=row.site or "Unmapped",
                state=row.state or "Unmapped",
                approvedBy=str(row.approved_by) if row.approved_by else None,
                attachmentBundleUrl=row.attachment_url,
                status=_gst_display_status(row.journal_status, row.is_reversal),
            )
        )

    return GstInputEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 8.4 — GST Input Footer / Summary
# ──────────────────────────────────────────────────────────────────────────────
async def get_gst_input_footer(
    db: AsyncSession,
    *,
    gl_code: str,
) -> GstInputFooterData:
    account = await _resolve_gst_input_account(db, gl_code)

    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(
                        case(
                            (LedgerEntry.entry_type == "DR", LedgerEntry.amount),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(
                        case(
                            (LedgerEntry.entry_type == "CR", LedgerEntry.amount),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("total_credit"),
            ).where(LedgerEntry.account_id == account.id)
        )
    ).one()

    total_debit: Decimal = row.total_debit or Decimal("0")
    total_credit: Decimal = row.total_credit or Decimal("0")
    # GST Input is an asset — closing balance can never go below zero in valid books
    closing = max(total_debit - total_credit, Decimal("0"))

    return GstInputFooterData(
        totalDebit=total_debit,
        totalCredit=total_credit,
        closingTotalTaxAsset=closing,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Conveyance Payable Ledger (L2001001) — shared helper
# ──────────────────────────────────────────────────────────────────────────────

async def _resolve_conveyance_account(db: AsyncSession, gl_code: str) -> Account:
    account = (
        await db.execute(select(Account).where(Account.gl_code == gl_code))
    ).scalar_one_or_none()

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{gl_code}' does not exist.",
                "glCode": gl_code,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": (
                    f"'{gl_code}' is a folder/group account. "
                    "Only postable leaf accounts accept conveyance payable postings."
                ),
                "glCode": gl_code,
            },
        )
    if account.nature != "LIABILITY":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_LIABILITY",
                "message": (
                    f"'{gl_code}' has nature='{account.nature}'. "
                    "Conveyance payable requires a LIABILITY-nature GL account."
                ),
                "glCode": gl_code,
            },
        )

    return account


# ──────────────────────────────────────────────────────────────────────────────
# EP 9.2 — Conveyance Payable Header
# ──────────────────────────────────────────────────────────────────────────────
async def get_conveyance_header(
    db: AsyncSession,
    *,
    gl_code: str,
) -> ConveyancePayableHeaderData:
    account = await _resolve_conveyance_account(db, gl_code)

    parent_code = "L2001"
    if account.parent_id is not None:
        parent = (
            await db.execute(select(Account).where(Account.id == account.parent_id))
        ).scalar_one_or_none()
        if parent:
            parent_code = parent.gl_code

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    fy_name = fy.name if fy else "N/A"

    ob_amount = Decimal("0.00")
    if fy:
        ob = (
            await db.execute(
                select(AccountOpeningBalance).where(
                    AccountOpeningBalance.account_id == account.id,
                    AccountOpeningBalance.sub_ledger_id.is_(None),
                    AccountOpeningBalance.financial_year_id == fy.id,
                )
            )
        ).scalar_one_or_none()
        if ob:
            ob_amount = ob.opening_balance

    return ConveyancePayableHeaderData(
        glCode=account.gl_code,
        ledgerName=account.name,
        parentAccount=parent_code,
        accountType="Liability",
        financialYear=fy_name,
        openingBalance=ob_amount,
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 9.3 — Conveyance Payable Data Grid (Paginated)
# ──────────────────────────────────────────────────────────────────────────────
async def get_conveyance_entries(
    db: AsyncSession,
    *,
    gl_code: str,
    page: int,
    limit: int,
    from_date: date | None,
    to_date: date | None,
    entry_type_filter: str | None,
    status_filter: str | None,
) -> ConveyancePayableEntriesData:
    _validate_date_range(from_date, to_date)
    account = await _resolve_conveyance_account(db, gl_code)

    CounterpartyAccount = aliased(Account)
    CustomerSL = aliased(SubLedger)

    # Correlated subquery: first attachment URL for each journal entry.
    # EC-1: Payment (DR) entries always receive null in Python below — not here.
    attachment_url_sq = (
        select(JournalAttachment.file_url)
        .where(JournalAttachment.journal_entry_id == LedgerEntry.journal_entry_id)
        .order_by(JournalAttachment.id.asc())
        .limit(1)
        .correlate(LedgerEntry)
        .scalar_subquery()
    )

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type,
            LedgerEntry.amount,
            LedgerEntry.running_balance,
            LedgerEntry.date,
            LedgerEntry.state,
            JournalEntry.voucher_number,
            JournalEntry.narration,
            JournalEntry.source_ref_no.label("claim_id"),
            JournalEntry.approved_by,
            JournalEntry.status.label("journal_status"),
            CounterpartyAccount.gl_code.label("counterparty_gl"),
            CounterpartyAccount.name.label("counterparty_name"),
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
            attachment_url_sq.label("attachment_url"),
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(CounterpartyAccount, LedgerEntry.counterparty_account_id == CounterpartyAccount.id)
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(LedgerEntry.account_id == account.id)
    )

    # ── Filters ──────────────────────────────────────────────────────────────
    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)

    if entry_type_filter and entry_type_filter.lower() != "all":
        db_type = "CR" if entry_type_filter.lower() == "expense" else "DR"
        base_q = base_q.where(LedgerEntry.entry_type == db_type)

    # "Posted" = expense (CR) entries that are fully posted
    # "Paid"   = payment (DR) entries that are fully posted
    if status_filter and status_filter.lower() not in ("all", ""):
        if status_filter.lower() == "posted":
            base_q = base_q.where(
                LedgerEntry.entry_type == "CR",
                JournalEntry.status == "POSTED",
            )
        elif status_filter.lower() == "paid":
            base_q = base_q.where(
                LedgerEntry.entry_type == "DR",
                JournalEntry.status == "POSTED",
            )

    # ── Count ────────────────────────────────────────────────────────────────
    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    rows = (
        await db.execute(
            base_q.order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    entries = []
    for row in rows:
        is_dr = row.entry_type == "DR"

        # "GL_CODE - Account Name" format, matching the spec example
        counterparty = None
        if row.counterparty_gl and row.counterparty_name:
            counterparty = f"{row.counterparty_gl} - {row.counterparty_name}"
        elif row.counterparty_name:
            counterparty = row.counterparty_name

        # EC-1: attachmentBundleUrl is always null for Payment rows
        attachment_url = None if is_dr else row.attachment_url

        # Expense posted → "Posted"; Payment posted → "Paid"; else "Draft"
        if row.journal_status == "POSTED":
            display_status = "Paid" if is_dr else "Posted"
        else:
            display_status = "Draft"

        entries.append(
            ConveyancePayableEntry(
                id=str(row.entry_id),
                date=row.date,
                voucherNo=row.voucher_number,
                voucherLink=None,
                entryType="Payment" if is_dr else "Expense",
                debit=row.amount if is_dr else None,
                credit=None if is_dr else row.amount,
                balance=abs(row.running_balance or Decimal("0")),
                narration=row.narration,
                claimId=row.claim_id if not is_dr else "-",
                period=row.date.strftime("%b-%y") if row.date else None,
                counterparty=counterparty or "-",
                approvedBy=str(row.approved_by) if row.approved_by else "-",
                attachmentBundleUrl=attachment_url,
                costCenter=row.cost_center or "Unmapped",
                customer=row.customer or "-",
                site=row.site or "-",
                state=row.state or "-",
                status=display_status,
            )
        )

    return ConveyancePayableEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 9.4 — Conveyance Payable Footer / Summary
# ──────────────────────────────────────────────────────────────────────────────
async def get_conveyance_footer(
    db: AsyncSession,
    *,
    gl_code: str,
) -> ConveyancePayableFooterData:
    account = await _resolve_conveyance_account(db, gl_code)

    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_payments"),
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_claims"),
                func.count(
                    case((LedgerEntry.entry_type == "CR", 1))
                ).label("total_visits"),
            ).where(LedgerEntry.account_id == account.id)
        )
    ).one()

    total_payments: Decimal = row.total_payments or Decimal("0")
    total_claims: Decimal = row.total_claims or Decimal("0")
    # Closing liability = total credits (claims) − total debits (payments)
    closing = max(total_claims - total_payments, Decimal("0"))

    return ConveyancePayableFooterData(
        totalPayments=total_payments,
        totalClaims=total_claims,
        totalVisits=str(row.total_visits or 0),
        closingOutstandingLiability=closing,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Salary & Compliance Liability Ledger (L2002XXX) — shared helpers
# ──────────────────────────────────────────────────────────────────────────────

_SALARY_LIABILITY_GL_PATTERN = re.compile(r"^L2002(00[1-9])$")

# Category label per GL code — drives the "category" field in the header response
_SALARY_LIABILITY_CATEGORY: dict[str, str] = {
    "L2002001": "Employee Payables",
    "L2002002": "Statutory Payables",
    "L2002003": "Statutory Payables",
    "L2002004": "Statutory Payables",
    "L2002005": "Employee Payables",
    "L2002006": "Statutory Payables",
    "L2002007": "Statutory Payables",
    "L2002008": "Statutory Payables",
    "L2002009": "Statutory Payables",
}


async def _resolve_salary_liability_account(db: AsyncSession, gl_code: str) -> Account:
    if not _SALARY_LIABILITY_GL_PATTERN.match(gl_code):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_INVALID_RANGE",
                "message": (
                    f"'{gl_code}' is not a valid salary liability GL code. "
                    "Expected L2002001 through L2002009."
                ),
                "glCode": gl_code,
            },
        )

    account = (
        await db.execute(select(Account).where(Account.gl_code == gl_code))
    ).scalar_one_or_none()

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{gl_code}' does not exist.",
                "glCode": gl_code,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": (
                    f"'{gl_code}' is a folder/group account. "
                    "Only postable leaf accounts accept salary liability postings."
                ),
                "glCode": gl_code,
            },
        )
    if account.nature != "LIABILITY":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_LIABILITY",
                "message": (
                    f"'{gl_code}' has nature='{account.nature}'. "
                    "Salary liability ledger requires a LIABILITY-nature GL account."
                ),
                "glCode": gl_code,
            },
        )

    return account


def _format_running_balance(amount: Decimal | None) -> str:
    """Format a running balance as '12345.00 CR' or '500.00 DR'."""
    val = amount or Decimal("0")
    balance_type = "CR" if val >= 0 else "DR"
    return f"{abs(val):.2f} {balance_type}"


def _salary_voucher_type_display(voucher_type: str | None) -> str:
    """Map DB voucher_type to the display value expected by the frontend."""
    if voucher_type in ("JOURNAL_VOUCHER", "JV"):
        return "JV"
    if voucher_type in ("PAYMENT_VOUCHER", "PAYMENT", "Payment"):
        return "Payment"
    return voucher_type or "JV"


# ──────────────────────────────────────────────────────────────────────────────
# EP 11.2 — Salary & Compliance Header
# ──────────────────────────────────────────────────────────────────────────────
async def get_salary_liability_header(
    db: AsyncSession,
    *,
    gl_code: str,
) -> SalaryLiabilityHeaderData:
    account = await _resolve_salary_liability_account(db, gl_code)

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    fy_name = fy.name if fy else "N/A"

    ob_amount = Decimal("0.00")
    if fy:
        ob = (
            await db.execute(
                select(AccountOpeningBalance).where(
                    AccountOpeningBalance.account_id == account.id,
                    AccountOpeningBalance.sub_ledger_id.is_(None),
                    AccountOpeningBalance.financial_year_id == fy.id,
                )
            )
        ).scalar_one_or_none()
        if ob:
            ob_amount = ob.opening_balance

    return SalaryLiabilityHeaderData(
        accountName=account.name,
        glCode=account.gl_code,
        openingBalance=f"{ob_amount:.2f} CR",
        company="iSmart",
        fiscalPeriod=fy_name,
        currency="INR",
        accountType="Current Liability",
        category=_SALARY_LIABILITY_CATEGORY.get(gl_code, "Employee Payables"),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 11.3 — Salary & Compliance Data Grid (Paginated)
# ──────────────────────────────────────────────────────────────────────────────
async def get_salary_liability_entries(
    db: AsyncSession,
    *,
    gl_code: str,
    page: int,
    limit: int,
    from_date: date | None,
    to_date: date | None,
    batch_search: str | None,
) -> SalaryLiabilityEntriesData:
    _validate_date_range(from_date, to_date)
    account = await _resolve_salary_liability_account(db, gl_code)

    CounterpartyAccount = aliased(Account)
    CustomerSL = aliased(SubLedger)

    # First attachment URL per journal entry.
    # EC (spec §11.5): Payment rows silence referenceDoc in Python, not here.
    attachment_url_sq = (
        select(JournalAttachment.file_url)
        .where(JournalAttachment.journal_entry_id == LedgerEntry.journal_entry_id)
        .order_by(JournalAttachment.id.asc())
        .limit(1)
        .correlate(LedgerEntry)
        .scalar_subquery()
    )

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type,
            LedgerEntry.amount,
            LedgerEntry.running_balance,
            LedgerEntry.date,
            LedgerEntry.state,
            JournalEntry.voucher_number,
            JournalEntry.voucher_type,
            JournalEntry.narration,
            JournalEntry.source_ref_no.label("batch"),
            JournalEntry.approved_by,
            JournalEntry.created_by,
            JournalEntry.status.label("journal_status"),
            CounterpartyAccount.gl_code.label("counterparty_gl"),
            CounterpartyAccount.name.label("counterparty_name"),
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
            attachment_url_sq.label("attachment_url"),
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(CounterpartyAccount, LedgerEntry.counterparty_account_id == CounterpartyAccount.id)
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(LedgerEntry.account_id == account.id)
    )

    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)
    if batch_search:
        base_q = base_q.where(JournalEntry.source_ref_no.ilike(f"%{batch_search}%"))

    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    rows = (
        await db.execute(
            base_q
            .order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    base_sr = (page - 1) * limit
    entries: list[SalaryLiabilityEntry] = []

    for i, row in enumerate(rows):
        is_dr = row.entry_type == "DR"

        counterparty = None
        if row.counterparty_gl and row.counterparty_name:
            counterparty = f"{row.counterparty_gl} - {row.counterparty_name}"
        elif row.counterparty_name:
            counterparty = row.counterparty_name

        # EC (spec §11.5): referenceDoc is always null for Payment (DR) rows
        reference_doc = None if is_dr else row.attachment_url

        # Prefer approved_by for posted entries; fall back to created_by
        posted_by = row.approved_by or row.created_by
        posted_by = str(posted_by) if posted_by else None  # UUID columns since 0024

        entries.append(
            SalaryLiabilityEntry(
                srNo=base_sr + i + 1,
                date=row.date,
                voucherType=_salary_voucher_type_display(row.voucher_type),
                voucherNo=row.voucher_number,
                costCenter=row.cost_center or None,
                department=None,  # HR Module bridge not yet connected
                customer=row.customer or None,
                site=row.site or None,
                state=row.state or None,
                referenceDoc=reference_doc,
                narration=row.narration,
                batch=row.batch,
                postedBy=posted_by,
                debit=row.amount if is_dr else None,
                credit=None if is_dr else row.amount,
                counterparty=counterparty,
                runningBalance=_format_running_balance(row.running_balance),
            )
        )

    return SalaryLiabilityEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 11.4 — Salary & Compliance Footer
# ──────────────────────────────────────────────────────────────────────────────
async def get_salary_liability_footer(
    db: AsyncSession,
    *,
    gl_code: str,
) -> SalaryLiabilityFooterData:
    account = await _resolve_salary_liability_account(db, gl_code)

    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_credit"),
                func.count(LedgerEntry.id).label("total_transactions"),
            ).where(LedgerEntry.account_id == account.id)
        )
    ).one()

    total_debit: Decimal = row.total_debit or Decimal("0")
    total_credit: Decimal = row.total_credit or Decimal("0")
    # Liability closing = total credits (payroll booked) minus total debits (bank payouts)
    closing = max(total_credit - total_debit, Decimal("0"))

    return SalaryLiabilityFooterData(
        closingBalance=closing,
        closingBalanceType="Liability",
        totalPayable=total_credit,
        pendingPayments=closing,
        totalTransactions=row.total_transactions or 0,
    )


# ──────────────────────────────────────────────────────────────────────────────
# TDS Payable Ledger (L2003XXX) — shared helpers
# ──────────────────────────────────────────────────────────────────────────────

_TDS_PAYABLE_GL_PATTERN = re.compile(r"^L2003.+$", re.IGNORECASE)

# Company TAN — hardcoded per spec (no CompanySettings table yet)
_COMPANY_TAN = "MUMR12345F"


async def _resolve_tds_payable_account(db: AsyncSession, gl_code: str) -> Account:
    """Validate gl_code is within L2003XXX range and return the leaf Account."""
    if gl_code.upper() == "L2003":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "GL_FOLDER_NOT_ALLOWED",
                "message": (
                    "L2003 is a folder account and cannot be used as a TDS payable ledger. "
                    "Provide a postable leaf code within the L2003XXX range (e.g. L2003001)."
                ),
                "glCode": gl_code,
            },
        )
    if not _TDS_PAYABLE_GL_PATTERN.match(gl_code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_TDS_PAYABLE_GL_CODE",
                "message": (
                    "glCode must be within the TDS payable L2003XXX range. "
                    "Code must start with 'L2003' followed by at least one character "
                    "(e.g. L2003001)."
                ),
                "glCode": gl_code,
            },
        )

    account = (
        await db.execute(select(Account).where(Account.gl_code == gl_code))
    ).scalar_one_or_none()

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{gl_code}' does not exist.",
                "glCode": gl_code,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": (
                    f"'{gl_code}' is a folder/group account. "
                    "Only postable leaf accounts accept TDS payable postings."
                ),
                "glCode": gl_code,
            },
        )
    if account.nature != "LIABILITY":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_LIABILITY",
                "message": (
                    f"'{gl_code}' has nature='{account.nature}'. "
                    "TDS payable requires a LIABILITY-nature GL account."
                ),
                "glCode": gl_code,
            },
        )

    return account


# ──────────────────────────────────────────────────────────────────────────────
# EP 12.2 — TDS Payable Header
# ──────────────────────────────────────────────────────────────────────────────
async def get_tds_payable_header(
    db: AsyncSession,
    *,
    gl_code: str,
) -> TdsPayableHeaderData:
    await _resolve_tds_payable_account(db, gl_code)

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    fy_name = fy.name if fy else "N/A"

    return TdsPayableHeaderData(
        companyName="iSmart",
        tanNumber=_COMPANY_TAN,
        financialYear=fy_name,
        quarter=_date_to_quarter(date.today()),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 12.3 — TDS Payable Data Grid (Paginated)
# ──────────────────────────────────────────────────────────────────────────────
async def get_tds_payable_entries(
    db: AsyncSession,
    *,
    gl_code: str,
    page: int,
    limit: int,
    search: str | None,
) -> TdsPayableEntriesData:
    account = await _resolve_tds_payable_account(db, gl_code)

    base_q = (
        select(
            TdsPayableEntry.id.label("entry_id"),
            TdsPayableEntry.vendor_code,
            TdsPayableEntry.vendor_name,
            TdsPayableEntry.vendor_pan,
            TdsPayableEntry.invoice_no,
            TdsPayableEntry.invoice_date,
            TdsPayableEntry.po_no,
            TdsPayableEntry.tds_section,
            TdsPayableEntry.nature_of_payment,
            TdsPayableEntry.gross_amount,
            TdsPayableEntry.taxable_amount,
            TdsPayableEntry.tds_rate,
            TdsPayableEntry.net_payable,
            TdsPayableEntry.remarks,
            LedgerEntry.date.label("date"),
            LedgerEntry.entry_type,
            LedgerEntry.amount,
            LedgerEntry.running_balance,
            JournalEntry.voucher_number,
            JournalEntry.voucher_type,
            JournalEntry.narration.label("particulars"),
            JournalEntry.ref_no.label("reference"),
            JournalEntry.status.label("journal_status"),
        )
        .join(LedgerEntry, TdsPayableEntry.ledger_entry_id == LedgerEntry.id)
        .join(JournalEntry, TdsPayableEntry.journal_entry_id == JournalEntry.id)
        .where(TdsPayableEntry.account_id == account.id)
    )

    if search:
        term = f"%{search}%"
        base_q = base_q.where(
            or_(
                TdsPayableEntry.vendor_name.ilike(term),
                TdsPayableEntry.invoice_no.ilike(term),
                JournalEntry.voucher_number.ilike(term),
            )
        )

    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    rows = (
        await db.execute(
            base_q
            .order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    base_line = (page - 1) * limit
    entries: list[TdsPayableGridEntry] = []

    for i, row in enumerate(rows):
        # CR = vendor invoice booked → tdsCredit (green), liability increases
        # DR = challan paid to govt → tdsDebit (red), liability decreases
        is_cr = row.entry_type == "CR"

        entries.append(
            TdsPayableGridEntry(
                line=base_line + i + 1,
                postingDate=row.date,
                voucherType="JV" if is_cr else "Payment",
                voucherNo=row.voucher_number,
                reference=row.reference,
                particulars=row.particulars,
                invoiceNo=row.invoice_no,
                invoiceDate=row.invoice_date,
                poNo=row.po_no,
                tdsSection=row.tds_section,
                natureOfPayment=row.nature_of_payment,
                grossAmount=row.gross_amount or Decimal("0"),
                taxableAmount=row.taxable_amount or Decimal("0"),
                tdsRate=row.tds_rate or Decimal("0"),
                tdsDebit=None if is_cr else row.amount,
                tdsCredit=row.amount if is_cr else None,
                netPayable=row.net_payable or Decimal("0"),
                cumulativeBalance=row.running_balance or Decimal("0"),
                vendorCode=row.vendor_code,
                vendorName=row.vendor_name,
                pan=row.vendor_pan,
                status="Posted" if is_cr else "Paid",
                remarks=row.remarks,
            )
        )

    return TdsPayableEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 12.4 — TDS Payable Footer / Summary
# ──────────────────────────────────────────────────────────────────────────────
async def get_tds_payable_footer(
    db: AsyncSession,
    *,
    gl_code: str,
) -> TdsPayableFooterData:
    account = await _resolve_tds_payable_account(db, gl_code)

    # Overall totals across all entries for this account
    totals = (
        await db.execute(
            select(
                func.count(TdsPayableEntry.id).label("total_transactions"),
                func.coalesce(
                    func.sum(TdsPayableEntry.gross_amount), Decimal("0")
                ).label("total_gross"),
                func.coalesce(
                    func.sum(TdsPayableEntry.net_payable), Decimal("0")
                ).label("total_net_payable"),
                func.coalesce(
                    func.sum(
                        case(
                            (LedgerEntry.entry_type == "CR", LedgerEntry.amount),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("total_tds_deducted"),
                func.coalesce(
                    func.sum(
                        case(
                            (LedgerEntry.entry_type == "DR", LedgerEntry.amount),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("total_paid_to_govt"),
            )
            .join(LedgerEntry, TdsPayableEntry.ledger_entry_id == LedgerEntry.id)
            .where(TdsPayableEntry.account_id == account.id)
        )
    ).one()

    total_txn: int = totals.total_transactions or 0
    total_gross: Decimal = totals.total_gross or Decimal("0")
    total_net: Decimal = totals.total_net_payable or Decimal("0")
    total_tds_deducted: Decimal = totals.total_tds_deducted or Decimal("0")
    tds_paid: Decimal = totals.total_paid_to_govt or Decimal("0")
    tds_outstanding = total_tds_deducted - tds_paid

    # Section-wise breakdown — only CR rows carry meaningful TDS section data
    section_rows = (
        await db.execute(
            select(
                TdsPayableEntry.tds_section.label("section"),
                func.sum(LedgerEntry.amount).label("section_amount"),
                func.count(TdsPayableEntry.id).label("count"),
            )
            .join(LedgerEntry, TdsPayableEntry.ledger_entry_id == LedgerEntry.id)
            .where(
                TdsPayableEntry.account_id == account.id,
                LedgerEntry.entry_type == "CR",
                TdsPayableEntry.tds_section.is_not(None),
            )
            .group_by(TdsPayableEntry.tds_section)
            .order_by(func.sum(LedgerEntry.amount).desc())
        )
    ).all()

    breakdown = [
        TdsSectionItem(
            section=r.section,
            amount=r.section_amount or Decimal("0"),
            transactionCount=r.count,
        )
        for r in section_rows
    ]

    most_common: MostCommonSection | None = None
    if section_rows:
        top = max(section_rows, key=lambda r: r.count)
        most_common = MostCommonSection(section=top.section, count=top.count)

    avg_tds = (
        (total_tds_deducted / total_txn).quantize(Decimal("0.01"))
        if total_txn > 0
        else Decimal("0")
    )

    return TdsPayableFooterData(
        totalTransactions=total_txn,
        totalGrossAmount=total_gross,
        totalTdsDeducted=total_tds_deducted,
        tdsPaidToGovt=tds_paid,
        tdsOutstanding=tds_outstanding,
        tdsSectionBreakdown=breakdown,
        mostCommonSection=most_common,
        totalNetPayable=total_net,
        avgTdsPerTransaction=avg_tds,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Employee Reliever Account (L2001002) — shared helper
# ──────────────────────────────────────────────────────────────────────────────

async def _resolve_employee_reliever_account(db: AsyncSession, gl_code: str) -> Account:
    account = (
        await db.execute(select(Account).where(Account.gl_code == gl_code))
    ).scalar_one_or_none()

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{gl_code}' does not exist.",
                "glCode": gl_code,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": (
                    f"'{gl_code}' is a folder/group account. "
                    "Only postable leaf accounts accept employee reliever postings."
                ),
                "glCode": gl_code,
            },
        )
    if account.nature != "LIABILITY":
        detail = {
            "code": "GL_NOT_LIABILITY",
            "message": (
                f"'{gl_code}' has nature='{account.nature}'. "
                "Employee reliever account requires a LIABILITY-nature GL account."
            ),
            "glCode": gl_code,
        }
        # The reliever expense ledger has its own fixed endpoints; point callers there.
        if gl_code == _RELIEVER_EXPENSE_GL_CODE:
            detail["message"] += (
                f" The reliever expense ledger for {gl_code} is served at "
                f"{_RELIEVER_EXPENSE_ENDPOINT}/header, /entries and /footer."
            )
            detail["useEndpoint"] = f"{_RELIEVER_EXPENSE_ENDPOINT}/header"
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)

    return account


# ──────────────────────────────────────────────────────────────────────────────
# EP 10.2 — Employee Reliever Header
# ──────────────────────────────────────────────────────────────────────────────
async def get_employee_reliever_header(
    db: AsyncSession,
    *,
    gl_code: str,
) -> EmployeeRelieverHeaderData:
    account = await _resolve_employee_reliever_account(db, gl_code)

    parent_code = "L2001"
    if account.parent_id is not None:
        parent = (
            await db.execute(select(Account).where(Account.id == account.parent_id))
        ).scalar_one_or_none()
        if parent:
            parent_code = parent.gl_code

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    fy_name = fy.name if fy else "N/A"

    ob_amount = Decimal("0.00")
    if fy:
        ob = (
            await db.execute(
                select(AccountOpeningBalance).where(
                    AccountOpeningBalance.account_id == account.id,
                    AccountOpeningBalance.sub_ledger_id.is_(None),
                    AccountOpeningBalance.financial_year_id == fy.id,
                )
            )
        ).scalar_one_or_none()
        if ob:
            ob_amount = ob.opening_balance

    return EmployeeRelieverHeaderData(
        glCode=account.gl_code,
        ledgerName=account.name,
        parentAccount=parent_code,
        accountType="Liability",
        financialYear=fy_name,
        openingBalance=ob_amount,
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 10.3 — Employee Reliever Data Grid (Paginated)
# ──────────────────────────────────────────────────────────────────────────────
async def get_employee_reliever_entries(
    db: AsyncSession,
    *,
    gl_code: str,
    page: int,
    limit: int,
    from_date: date | None,
    to_date: date | None,
    entry_type_filter: str | None,
    status_filter: str | None,
) -> EmployeeRelieverEntriesData:
    _validate_date_range(from_date, to_date)
    account = await _resolve_employee_reliever_account(db, gl_code)

    CounterpartyAccount = aliased(Account)
    CustomerSL = aliased(SubLedger)

    # Correlated subquery: first attachment URL for each journal entry.
    # EC-1: Payment (DR) entries always receive null in Python below.
    attachment_url_sq = (
        select(JournalAttachment.file_url)
        .where(JournalAttachment.journal_entry_id == LedgerEntry.journal_entry_id)
        .order_by(JournalAttachment.id.asc())
        .limit(1)
        .correlate(LedgerEntry)
        .scalar_subquery()
    )

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type,
            LedgerEntry.amount,
            LedgerEntry.running_balance,
            LedgerEntry.date,
            LedgerEntry.state,
            JournalEntry.voucher_number,
            JournalEntry.narration,
            JournalEntry.source_ref_no.label("claim_id"),
            JournalEntry.approved_by,
            JournalEntry.status.label("journal_status"),
            CounterpartyAccount.gl_code.label("counterparty_gl"),
            CounterpartyAccount.name.label("counterparty_name"),
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
            attachment_url_sq.label("attachment_url"),
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(CounterpartyAccount, LedgerEntry.counterparty_account_id == CounterpartyAccount.id)
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(LedgerEntry.account_id == account.id)
    )

    # ── Filters ──────────────────────────────────────────────────────────────
    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)

    if entry_type_filter and entry_type_filter.lower() != "all":
        db_type = "CR" if entry_type_filter.lower() == "expense" else "DR"
        base_q = base_q.where(LedgerEntry.entry_type == db_type)

    # "Posted" = expense (CR) entries that are fully posted
    # "Paid"   = payment (DR) entries that are fully posted
    if status_filter and status_filter.lower() not in ("all", ""):
        if status_filter.lower() == "posted":
            base_q = base_q.where(
                LedgerEntry.entry_type == "CR",
                JournalEntry.status == "POSTED",
            )
        elif status_filter.lower() == "paid":
            base_q = base_q.where(
                LedgerEntry.entry_type == "DR",
                JournalEntry.status == "POSTED",
            )

    # ── Count ────────────────────────────────────────────────────────────────
    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    rows = (
        await db.execute(
            base_q.order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    entries = []
    for row in rows:
        is_dr = row.entry_type == "DR"

        counterparty = None
        if row.counterparty_gl and row.counterparty_name:
            counterparty = f"{row.counterparty_gl} - {row.counterparty_name}"
        elif row.counterparty_name:
            counterparty = row.counterparty_name

        # EC-1: attachmentBundleUrl is always null for Payment rows
        attachment_url = None if is_dr else row.attachment_url

        # Expense posted → "Posted"; Payment posted → "Paid"; else "Draft"
        if row.journal_status == "POSTED":
            display_status = "Paid" if is_dr else "Posted"
        else:
            display_status = "Draft"

        entries.append(
            EmployeeRelieverEntry(
                id=str(row.entry_id),
                date=row.date,
                voucherNo=row.voucher_number,
                voucherLink=None,
                entryType="Payment" if is_dr else "Expense",
                debit=row.amount if is_dr else None,
                credit=None if is_dr else row.amount,
                balance=abs(row.running_balance or Decimal("0")),
                narration=row.narration,
                claimId=row.claim_id if not is_dr else "-",
                period=row.date.strftime("%b-%y") if row.date else None,
                counterparty=counterparty or "-",
                approvedBy=str(row.approved_by) if row.approved_by else "-",
                attachmentBundleUrl=attachment_url,
                costCenter=row.cost_center or "Unmapped",
                customer=row.customer or "-",
                site=row.site or "-",
                state=row.state or "-",
                status=display_status,
            )
        )

    return EmployeeRelieverEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 10.4 — Employee Reliever Footer / Summary
# ──────────────────────────────────────────────────────────────────────────────
async def get_employee_reliever_footer(
    db: AsyncSession,
    *,
    gl_code: str,
) -> EmployeeRelieverFooterData:
    account = await _resolve_employee_reliever_account(db, gl_code)

    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_payments"),
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_claims"),
            ).where(LedgerEntry.account_id == account.id)
        )
    ).one()

    total_payments: Decimal = row.total_payments or Decimal("0")
    total_claims: Decimal = row.total_claims or Decimal("0")
    closing = max(total_claims - total_payments, Decimal("0"))

    return EmployeeRelieverFooterData(
        totalPayments=total_payments,
        totalClaims=total_claims,
        closingOutstandingLiability=closing,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Reliever Expense Ledger (X2002002001) — shared helpers
# ──────────────────────────────────────────────────────────────────────────────

_RELIEVER_EXPENSE_GL_CODE = "X2002002001"
_RELIEVER_EXPENSE_ENDPOINT = "/api/v1/account-master/ledger/expense/reliever"


def _format_expense_running_balance(amount: Decimal | None) -> str:
    running = amount or Decimal("0")
    balance_type = "DR" if running >= 0 else "CR"
    return f"{abs(running):.2f} {balance_type}"


def _reliever_expense_voucher_type_display(voucher_type: str | None) -> str:
    if voucher_type in ("PAYMENT_VOUCHER", "PAYMENT", "Payment"):
        return "Payment"
    if voucher_type == "PURCHASE_VOUCHER":
        return "Bulk Payment"
    if voucher_type in ("JOURNAL_VOUCHER", "JV"):
        return "Journal"
    if voucher_type in ("EXPENSE_VOUCHER", "EXPENSE"):
        return "Expense"
    return voucher_type or "Journal"


async def _resolve_reliever_expense_account(db: AsyncSession) -> Account:
    account = (
        await db.execute(select(Account).where(Account.gl_code == _RELIEVER_EXPENSE_GL_CODE))
    ).scalar_one_or_none()

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": (
                    f"GL account '{_RELIEVER_EXPENSE_GL_CODE}' does not exist."
                ),
                "glCode": _RELIEVER_EXPENSE_GL_CODE,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": (
                    f"'{_RELIEVER_EXPENSE_GL_CODE}' is a folder/group account. "
                    "Only postable leaf accounts are supported for reliever expense reporting."
                ),
                "glCode": _RELIEVER_EXPENSE_GL_CODE,
            },
        )
    if account.nature != "EXPENSE":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_EXPENSE",
                "message": (
                    f"'{_RELIEVER_EXPENSE_GL_CODE}' has nature='{account.nature}'. "
                    "Reliever expense reporting requires an EXPENSE-nature GL account."
                ),
                "glCode": _RELIEVER_EXPENSE_GL_CODE,
            },
        )

    return account


async def get_reliever_expense_header(
    db: AsyncSession,
) -> RelieverExpenseHeaderData:
    account = await _resolve_reliever_expense_account(db)

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    fy_name = fy.name if fy else "N/A"
    period = "N/A"
    opening_balance_date = "N/A"
    if fy:
        period = f"{fy.start_date.strftime('%b %Y')} - {fy.end_date.strftime('%b %Y')}"
        opening_balance_date = fy.start_date.strftime("%d-%b-%Y")

    opening_balance = Decimal("0.00")
    if fy:
        ob = (
            await db.execute(
                select(AccountOpeningBalance).where(
                    AccountOpeningBalance.account_id == account.id,
                    AccountOpeningBalance.sub_ledger_id.is_(None),
                    AccountOpeningBalance.financial_year_id == fy.id,
                )
            )
        ).scalar_one_or_none()
        if ob:
            opening_balance = ob.opening_balance

    total = await db.execute(
        select(
            func.count(RelieverExpenseModel.id),
            func.count(func.distinct(RelieverExpenseModel.reliever_name)),
            func.count(func.distinct(Site.id)),
        )
        .select_from(RelieverExpenseModel)
        .join(LedgerEntry, RelieverExpenseModel.ledger_entry_id == LedgerEntry.id)
        .outerjoin(JournalEntry, RelieverExpenseModel.journal_entry_id == JournalEntry.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .where(RelieverExpenseModel.account_id == account.id)
    )
    total_row = total.one()

    return RelieverExpenseHeaderData(
        glAccountCode=account.gl_code,
        accountName=account.name,
        accountType="Expense Account (Profit & Loss)",
        description="Temporary Staff Replacement Payments",
        financialYear=fy_name,
        period=period,
        totalSites=int(total_row[2] or 0),
        totalRelievers=int(total_row[1] or 0),
        totalTransactions=int(total_row[0] or 0),
        accountStatus="Active" if account.is_active else "Inactive",
        currency="INR (₹)",
        costCenter="Operations - Staff Management",
        openingBalance=opening_balance,
        openingBalanceDate=opening_balance_date,
        openingBalanceType="Expense Account | Temporary Staff Coverage",
    )


async def get_reliever_expense_entries(
    db: AsyncSession,
    *,
    page: int,
    limit: int,
    search: str | None,
    from_date: date | None,
    to_date: date | None,
) -> RelieverExpenseEntriesData:
    _validate_date_range(from_date, to_date)
    account = await _resolve_reliever_expense_account(db)

    CustomerSL = aliased(SubLedger)

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type,
            LedgerEntry.amount,
            LedgerEntry.running_balance,
            LedgerEntry.date,
            JournalEntry.voucher_number,
            JournalEntry.voucher_type,
            JournalEntry.narration,
            JournalEntry.approved_by,
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
            LedgerEntry.state,
            RelieverExpenseModel.reliever_name,
            RelieverExpenseModel.replaced_employee,
            RelieverExpenseModel.days,
        )
        .select_from(RelieverExpenseModel)
        .join(LedgerEntry, RelieverExpenseModel.ledger_entry_id == LedgerEntry.id)
        .join(JournalEntry, RelieverExpenseModel.journal_entry_id == JournalEntry.id)
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .where(
            RelieverExpenseModel.account_id == account.id,
            LedgerEntry.account_id == account.id,
        )
    )

    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)
    if search:
        search_term = f"%{search.strip()}%"
        base_q = base_q.where(
            or_(
                JournalEntry.voucher_number.ilike(search_term),
                JournalEntry.narration.ilike(search_term),
                RelieverExpenseModel.reliever_name.ilike(search_term),
                RelieverExpenseModel.replaced_employee.ilike(search_term),
                Site.name.ilike(search_term),
                CustomerSL.name.ilike(search_term),
                LedgerEntry.state.ilike(search_term),
            )
        )

    total: int = await db.scalar(select(func.count()).select_from(base_q.subquery())) or 0

    rows = (
        await db.execute(
            base_q.order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    entries: list[RelieverExpenseEntry] = []
    for row in rows:
        entries.append(
            RelieverExpenseEntry(
                date=row.date,
                voucherNo=row.voucher_number,
                type=_reliever_expense_voucher_type_display(row.voucher_type),
                debit=row.amount if row.entry_type == "DR" else None,
                credit=row.amount if row.entry_type == "CR" else None,
                balance=_format_expense_running_balance(row.running_balance),
                narration=row.narration,
                relieverName=row.reliever_name,
                replacedEmployee=row.replaced_employee,
                site=row.site or "-",
                customer=row.customer or "-",
                state=row.state or "-",
                days=row.days,
                approvedBy=str(row.approved_by) if row.approved_by else None,
            )
        )

    return RelieverExpenseEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


async def get_reliever_expense_footer(
    db: AsyncSession,
) -> RelieverExpenseFooterData:
    account = await _resolve_reliever_expense_account(db)

    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_credit"),
            )
            .select_from(RelieverExpenseModel)
            .join(LedgerEntry, RelieverExpenseModel.ledger_entry_id == LedgerEntry.id)
            .where(
                RelieverExpenseModel.account_id == account.id,
                LedgerEntry.account_id == account.id,
            )
        )
    ).one()

    total_debit: Decimal = row.total_debit or Decimal("0")
    total_credit: Decimal = row.total_credit or Decimal("0")
    net = total_debit - total_credit
    closing_balance = abs(net)
    closing_balance_type = "DR" if net >= 0 else "CR"

    opening_balance = Decimal("0.00")
    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    if fy:
        ob = (
            await db.execute(
                select(AccountOpeningBalance).where(
                    AccountOpeningBalance.account_id == account.id,
                    AccountOpeningBalance.sub_ledger_id.is_(None),
                    AccountOpeningBalance.financial_year_id == fy.id,
                )
            )
        ).scalar_one_or_none()
        if ob:
            opening_balance = ob.opening_balance

    return RelieverExpenseFooterData(
        openingBalance=opening_balance,
        totalDebit=total_debit,
        totalCredit=total_credit,
        closingBalance=closing_balance,
        closingBalanceType=closing_balance_type,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Vendor Ledger (L2005) — shared helpers
# ──────────────────────────────────────────────────────────────────────────────

_VENDOR_GL_PREFIX = "L2005"


def _get_vendor_category(gl_code: str | None) -> str:
    """Map a counterparty GL code to its expense category label.

    Called on Invoice (CR) rows only — Payment rows have no meaningful category.
    """
    if not gl_code:
        return "Other"
    if gl_code.startswith("A1"):
        return "Fixed Assets"
    if gl_code.startswith("X1001004"):
        return "HK Materials"
    if gl_code.startswith("A3005001") or gl_code.startswith("X2001004"):
        return "Uniforms"
    if gl_code == "X2001002002":
        return "Rent"
    return "Other"


async def _resolve_vendor_sub_ledger(
    db: AsyncSession, vendor_code: str
) -> tuple[SubLedger, Vendor | None]:
    """Look up a VENDOR sub-ledger by its gl_code and return it with its Vendor profile."""
    if not vendor_code.upper().startswith(_VENDOR_GL_PREFIX):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_VENDOR_CODE",
                "message": (
                    f"vendorCode must start with '{_VENDOR_GL_PREFIX}' "
                    "(e.g. L2005_001). Non-vendor GL codes are not accepted here."
                ),
                "vendorCode": vendor_code,
            },
        )

    sl = (
        await db.execute(
            select(SubLedger).where(
                SubLedger.gl_code == vendor_code,
                SubLedger.entity_type == "VENDOR",
            )
        )
    ).scalar_one_or_none()

    if sl is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "VENDOR_NOT_FOUND",
                "message": f"No VENDOR sub-ledger found for code '{vendor_code}'.",
                "vendorCode": vendor_code,
            },
        )

    vendor = (
        await db.execute(select(Vendor).where(Vendor.sub_ledger_id == sl.id))
    ).scalar_one_or_none()

    return sl, vendor


# ──────────────────────────────────────────────────────────────────────────────
# EP 13.2 — Vendor Ledger Header
# ──────────────────────────────────────────────────────────────────────────────
async def get_vendor_header(
    db: AsyncSession,
    *,
    vendor_code: str,
) -> VendorHeaderData:
    sl, vendor = await _resolve_vendor_sub_ledger(db, vendor_code)

    # Resolve the parent GL account for account name display
    parent_account = (
        await db.execute(select(Account).where(Account.id == sl.account_id))
    ).scalar_one_or_none()
    account_name = parent_account.name if parent_account else sl.name

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()

    # Opening balance — vendor sub-ledger level (not account level)
    opening_amount = Decimal("0.00")
    opening_type = "CR"
    if fy:
        ob = (
            await db.execute(
                select(AccountOpeningBalance).where(
                    AccountOpeningBalance.sub_ledger_id == sl.id,
                    AccountOpeningBalance.financial_year_id == fy.id,
                )
            )
        ).scalar_one_or_none()
        if ob:
            opening_amount = ob.opening_balance
            opening_type = ob.balance_type

    # Aggregate totals: CR = invoices (liability grows), DR = payments (liability shrinks)
    agg = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_payments"),
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_invoices"),
                func.count(
                    case((LedgerEntry.entry_type == "CR", LedgerEntry.id))
                ).label("invoice_count"),
            ).where(LedgerEntry.sub_ledger_id == sl.id)
        )
    ).one()

    total_payments: Decimal = agg.total_payments or Decimal("0")
    total_invoices: Decimal = agg.total_invoices or Decimal("0")
    invoice_count: int = int(agg.invoice_count or 0)

    # Outstanding = opening_ob + invoiced − paid
    ob_signed = opening_amount if opening_type.startswith("C") else -opening_amount
    net = ob_signed + total_invoices - total_payments
    outstanding = abs(net)
    outstanding_type = "CR" if net >= 0 else "DR"

    return VendorHeaderData(
        vendorInfo=VendorInfo(
            vendorCode=vendor_code,
            vendorName=sl.name,
            gstin=vendor.gstin if vendor else None,
            pan=vendor.pan if vendor else None,
            glAccountCode=vendor_code,
            accountName=account_name,
            tdsSection=vendor.tds_section if vendor else None,
            paymentTerms=vendor.payment_terms if vendor else None,
        ),
        balances=VendorBalances(
            openingBalance=opening_amount,
            openingBalanceType=opening_type,
            currentOutstanding=outstanding,
            currentOutstandingType=outstanding_type,
        ),
        summary=VendorSummary(
            totalInvoices=total_invoices,
            totalPayments=total_payments,
            pendingInvoicesCount=invoice_count,
        ),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 13.3 — Vendor Ledger Data Grid (Paginated)
# ──────────────────────────────────────────────────────────────────────────────
async def get_vendor_entries(
    db: AsyncSession,
    *,
    vendor_code: str,
    page: int,
    limit: int,
    from_date: date | None,
    to_date: date | None,
    search: str | None,
    entry_type: str | None,    # "Invoice" | "Payment"
    status_filter: str | None,
    category: str | None,      # "HK Materials" | "Fixed Assets" | "Uniforms" | "Rent"
) -> VendorEntriesData:
    _validate_date_range(from_date, to_date)
    sl, _ = await _resolve_vendor_sub_ledger(db, vendor_code)

    CounterpartyAccount = aliased(Account)
    CustomerSL = aliased(SubLedger)

    # First attachment URL per journal entry; null when none attached
    first_attachment_sq = (
        select(JournalAttachment.file_url)
        .where(JournalAttachment.journal_entry_id == LedgerEntry.journal_entry_id)
        .order_by(JournalAttachment.id.asc())
        .limit(1)
        .correlate(LedgerEntry)
        .scalar_subquery()
    )

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type.label("entry_type"),
            LedgerEntry.amount.label("amount"),
            LedgerEntry.running_balance.label("running_balance"),
            LedgerEntry.date.label("date"),
            LedgerEntry.state.label("state"),
            JournalEntry.voucher_number.label("voucher_number"),
            JournalEntry.narration.label("narration"),
            JournalEntry.source_ref_no.label("invoice_no"),
            JournalEntry.approved_by.label("approved_by"),
            JournalEntry.status.label("journal_status"),
            CounterpartyAccount.gl_code.label("counterparty_gl"),
            CounterpartyAccount.name.label("counterparty_name"),
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
            first_attachment_sq.label("attachment_url"),
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(CounterpartyAccount, LedgerEntry.counterparty_account_id == CounterpartyAccount.id)
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(LedgerEntry.sub_ledger_id == sl.id)
    )

    # ── Filters ──────────────────────────────────────────────────────────────
    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)
    if entry_type:
        db_type = "CR" if entry_type.lower() == "invoice" else "DR"
        base_q = base_q.where(LedgerEntry.entry_type == db_type)
    if status_filter:
        base_q = base_q.where(JournalEntry.status == status_filter.upper())
    if search:
        pattern = f"%{search}%"
        base_q = base_q.where(
            or_(
                JournalEntry.voucher_number.ilike(pattern),
                JournalEntry.narration.ilike(pattern),
                JournalEntry.source_ref_no.ilike(pattern),
            )
        )
    # Category filter applies only to invoice (CR) rows — payments don't carry a category
    if category:
        base_q = base_q.where(LedgerEntry.entry_type == "CR")
        if category == "Fixed Assets":
            base_q = base_q.where(CounterpartyAccount.gl_code.like("A1%"))
        elif category == "HK Materials":
            base_q = base_q.where(CounterpartyAccount.gl_code.like("X1001004%"))
        elif category == "Uniforms":
            base_q = base_q.where(
                or_(
                    CounterpartyAccount.gl_code.like("A3005001%"),
                    CounterpartyAccount.gl_code.like("X2001004%"),
                )
            )
        elif category == "Rent":
            base_q = base_q.where(CounterpartyAccount.gl_code == "X2001002002")

    # ── Count ────────────────────────────────────────────────────────────────
    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    rows = (
        await db.execute(
            base_q
            .order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    entries: list[VendorLedgerEntry] = []
    for row in rows:
        is_cr = row.entry_type == "CR"  # CR = Invoice (vendor liability increases)

        counterparty: str | None = None
        if row.counterparty_gl and row.counterparty_name:
            counterparty = f"{row.counterparty_gl} - {row.counterparty_name}"

        # Category only applies to invoice rows; payment rows don't have a meaningful category
        row_category = _get_vendor_category(row.counterparty_gl) if is_cr else None

        # For liability: positive running_balance = CR (we owe vendor), negative = DR (overpaid)
        running = row.running_balance or Decimal("0")
        balance_abs = abs(running)
        balance_type = "CR" if running >= 0 else "DR"
        balance_str = f"{balance_abs:.2f} {balance_type}"

        entries.append(
            VendorLedgerEntry(
                date=row.date,
                voucherNo=row.voucher_number,
                entryType="Invoice" if is_cr else "Payment",
                debit=row.amount if not is_cr else None,
                credit=row.amount if is_cr else None,
                balance=balance_str,
                narration=row.narration,
                invoice=row.invoice_no,
                counterparty=counterparty,
                type=row_category,
                approvedBy=str(row.approved_by) if row.approved_by else None,
                attachments=row.attachment_url,
                costCenter=row.cost_center,
                customer=row.customer,
                site=row.site,
                state=row.state,
            )
        )

    return VendorEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 13.4 — Vendor Ledger Footer / Summary
# ──────────────────────────────────────────────────────────────────────────────
async def get_vendor_footer(
    db: AsyncSession,
    *,
    vendor_code: str,
) -> VendorFooterData:
    sl, _ = await _resolve_vendor_sub_ledger(db, vendor_code)

    CounterpartyAccount = aliased(Account)

    # Single query: total DR, total CR, and category-wise CR sums
    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_credit"),
                # HK Materials: counterparty GL starts with X1001004
                func.coalesce(
                    func.sum(
                        case(
                            (
                                and_(
                                    LedgerEntry.entry_type == "CR",
                                    CounterpartyAccount.gl_code.like("X1001004%"),
                                ),
                                LedgerEntry.amount,
                            ),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("hk_materials"),
                # Fixed Assets: counterparty GL starts with A1
                func.coalesce(
                    func.sum(
                        case(
                            (
                                and_(
                                    LedgerEntry.entry_type == "CR",
                                    CounterpartyAccount.gl_code.like("A1%"),
                                ),
                                LedgerEntry.amount,
                            ),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("fixed_assets"),
                # Uniforms: A3005001% or X2001004%
                func.coalesce(
                    func.sum(
                        case(
                            (
                                and_(
                                    LedgerEntry.entry_type == "CR",
                                    or_(
                                        CounterpartyAccount.gl_code.like("A3005001%"),
                                        CounterpartyAccount.gl_code.like("X2001004%"),
                                    ),
                                ),
                                LedgerEntry.amount,
                            ),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("uniforms"),
                # Rent: exact match X2001002002
                func.coalesce(
                    func.sum(
                        case(
                            (
                                and_(
                                    LedgerEntry.entry_type == "CR",
                                    CounterpartyAccount.gl_code == "X2001002002",
                                ),
                                LedgerEntry.amount,
                            ),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("rent"),
            )
            .outerjoin(CounterpartyAccount, LedgerEntry.counterparty_account_id == CounterpartyAccount.id)
            .where(LedgerEntry.sub_ledger_id == sl.id)
        )
    ).one()

    total_debit: Decimal = row.total_debit or Decimal("0")
    total_credit: Decimal = row.total_credit or Decimal("0")
    net = total_credit - total_debit
    closing = abs(net)
    closing_type = "CR" if net >= 0 else "DR"

    return VendorFooterData(
        totalDebit=total_debit,
        totalCredit=total_credit,
        closingBalance=closing,
        closingBalanceType=closing_type,
        transactionCategoryBreakdown=VendorCategoryBreakdown(
            hkMaterials=row.hk_materials or Decimal("0"),
            fixedAssets=row.fixed_assets or Decimal("0"),
            uniforms=row.uniforms or Decimal("0"),
            rent=row.rent or Decimal("0"),
        ),
    )


# ──────────────────────────────────────────────────────────────────────────────
# Statutory GST Payable Ledger (L3000 Series) — shared helpers
# ──────────────────────────────────────────────────────────────────────────────

_GST_PAYABLE_GL_PATTERN = re.compile(r"^L300[123]$", re.IGNORECASE)

# Fixed metadata per GL code — gst_type, numeric rate, display string, ledger name
_GST_PAYABLE_META: dict[str, dict] = {
    "L3001": {"gst_type": "CGST", "rate": Decimal("9"),  "display_rate": "9%",  "ledger_name": "CGST Payable"},
    "L3002": {"gst_type": "SGST", "rate": Decimal("9"),  "display_rate": "9%",  "ledger_name": "SGST Payable"},
    "L3003": {"gst_type": "IGST", "rate": Decimal("18"), "display_rate": "18%", "ledger_name": "IGST Payable"},
}


async def _resolve_gst_payable_account(db: AsyncSession, gl_code: str) -> Account:
    """Validate gl_code is L3001, L3002, or L3003 and return the leaf Account."""
    normalized = gl_code.upper()
    if not _GST_PAYABLE_GL_PATTERN.match(normalized):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_GST_PAYABLE_GL_CODE",
                "message": (
                    "glCode must be one of L3001 (CGST), L3002 (SGST), or L3003 (IGST). "
                    f"'{gl_code}' is not a valid Statutory GST Payable GL code."
                ),
                "glCode": gl_code,
            },
        )

    account = (
        await db.execute(select(Account).where(Account.gl_code == normalized))
    ).scalar_one_or_none()

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{gl_code}' does not exist.",
                "glCode": gl_code,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": (
                    f"'{gl_code}' is a folder/group account. "
                    "Only postable leaf accounts accept GST Payable postings."
                ),
                "glCode": gl_code,
            },
        )
    if account.nature != "LIABILITY":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_LIABILITY",
                "message": (
                    f"'{gl_code}' has nature='{account.nature}'. "
                    "GST Payable ledger requires a LIABILITY-nature GL account."
                ),
                "glCode": gl_code,
            },
        )

    return account


def _gst_entry_type_display(voucher_type: str | None) -> str:
    """Map DB voucher_type to the display label used in the GST Payable grid."""
    if voucher_type in ("PAYMENT_VOUCHER", "PAYMENT"):
        return "Payment"
    return "Journal"


# ──────────────────────────────────────────────────────────────────────────────
# EP 14.2 — Statutory GST Payable Header
# ──────────────────────────────────────────────────────────────────────────────
async def get_statutory_gst_header(
    db: AsyncSession,
    *,
    gl_code: str,
) -> GstPayableHeaderData:
    account = await _resolve_gst_payable_account(db, gl_code)
    meta = _GST_PAYABLE_META[gl_code.upper()]

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    fy_name = fy.name if fy else "N/A"

    ob_amount = Decimal("0.00")
    if fy:
        ob = (
            await db.execute(
                select(AccountOpeningBalance).where(
                    AccountOpeningBalance.account_id == account.id,
                    AccountOpeningBalance.sub_ledger_id.is_(None),
                    AccountOpeningBalance.financial_year_id == fy.id,
                )
            )
        ).scalar_one_or_none()
        if ob:
            ob_amount = ob.opening_balance

    # Latest running_balance gives the current outstanding liability
    latest_balance = (
        await db.execute(
            select(LedgerEntry.running_balance)
            .where(LedgerEntry.account_id == account.id)
            .order_by(LedgerEntry.date.desc(), LedgerEntry.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    current_balance = latest_balance if latest_balance is not None else Decimal("0.00")
    balance_type = "CR" if current_balance >= 0 else "DR"

    return GstPayableHeaderData(
        ledgerName=meta["ledger_name"],
        glAccountCode=account.gl_code,
        accountName=account.name,
        financialYear=fy_name,
        period=date.today().strftime("%B %Y"),
        ledgerType="Liability",
        category="Source of Funds",
        gstType=meta["gst_type"],
        rate=meta["display_rate"],
        openingBalance=ob_amount,
        currentBalance=abs(current_balance),
        balanceType=balance_type,
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 14.3 — Statutory GST Payable Data Grid (Paginated)
# ──────────────────────────────────────────────────────────────────────────────
async def get_statutory_gst_entries(
    db: AsyncSession,
    *,
    gl_code: str,
    page: int,
    limit: int,
    search: str | None,
) -> GstPayableEntriesData:
    account = await _resolve_gst_payable_account(db, gl_code)
    meta = _GST_PAYABLE_META[gl_code.upper()]
    rate_factor = meta["rate"] / Decimal("100")   # 0.09 or 0.18
    gst_rate_display = meta["display_rate"]

    CustomerSL = aliased(SubLedger)

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type,
            LedgerEntry.amount,
            LedgerEntry.running_balance,
            LedgerEntry.date,
            JournalEntry.voucher_number,
            JournalEntry.voucher_type,
            JournalEntry.narration,
            JournalEntry.source_ref_no.label("invoice_no"),
            JournalEntry.status.label("journal_status"),
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .where(LedgerEntry.account_id == account.id)
    )

    if search:
        pattern = f"%{search}%"
        base_q = base_q.where(
            or_(
                JournalEntry.voucher_number.ilike(pattern),
                JournalEntry.narration.ilike(pattern),
                JournalEntry.source_ref_no.ilike(pattern),
            )
        )

    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    rows = (
        await db.execute(
            base_q
            .order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    entries: list[GstPayableEntry] = []
    for row in rows:
        is_cr = row.entry_type == "CR"  # CR = liability increases (sales invoice booked)
        amount = row.amount or Decimal("0")

        # taxableAmount only applies to invoice rows (CR); payment rows carry 0
        taxable = (amount / rate_factor).quantize(Decimal("0.01")) if is_cr else Decimal("0.00")

        running = row.running_balance or Decimal("0")
        balance_str = f"{abs(running):.2f} {'CR' if running >= 0 else 'DR'}"

        entries.append(
            GstPayableEntry(
                date=row.date,
                voucherNo=row.voucher_number,
                entryType=_gst_entry_type_display(row.voucher_type),
                debit=amount if not is_cr else None,
                credit=amount if is_cr else None,
                balance=balance_str,
                narration=row.narration,
                gstRate=gst_rate_display,
                taxableAmount=taxable,
                invoiceNo=row.invoice_no,
                counterparty=row.customer,
                siteLocation=row.site,
                status=_gst_display_status(row.journal_status, False),
            )
        )

    return GstPayableEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 14.4 — Statutory GST Payable Footer / Summary
# ──────────────────────────────────────────────────────────────────────────────
async def get_statutory_gst_footer(
    db: AsyncSession,
    *,
    gl_code: str,
) -> GstPayableFooterData:
    account = await _resolve_gst_payable_account(db, gl_code)

    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_credit"),
                func.count(LedgerEntry.id).label("total_count"),
            ).where(LedgerEntry.account_id == account.id)
        )
    ).one()

    total_debit: Decimal = row.total_debit or Decimal("0")
    total_credit: Decimal = row.total_credit or Decimal("0")
    # Outstanding liability = total tax collected minus tax remitted to government
    outstanding = total_credit - total_debit

    return GstPayableFooterData(
        totalDebit=total_debit,
        totalCredit=total_credit,
        outstandingLiability=max(outstanding, Decimal("0")),
        transactionCount=row.total_count or 0,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Revenue / Direct Income Ledger (R1001XXX) — shared helpers
# ──────────────────────────────────────────────────────────────────────────────

_REVENUE_GL_PATTERN = re.compile(r"^R1001.+$", re.IGNORECASE)

# The one exempt GL code: gstApplicable must be false for this code.
_REVENUE_EXEMPT_GL = "R1001002"

# Human-readable name for each revenue GL code (fallback to account.name if missing).
_REVENUE_LEDGER_NAMES: dict[str, str] = {
    "R1001001":    "House Keeping Charges",
    "R1001002":    "House Keeping Charges (Exempt)",
    "R1001003":    "Service Charges",
    "R1001004":    "Overseas Consultancy Service Fees (Export)",
    "R1001005001": "HK Material",
    "R1001005002": "Cleaning Consumable",
    "R1001007":    "Deep Cleaning Charges",
    "R1001008":    "Rent on Machinery",
    "R1001009":    "Manpower Services",
    "R1001010":    "Pest Control Charges",
}

# Maps voucher_type stored in the DB to the UI label shown in the data grid.
_REVENUE_ENTRY_TYPE_LABELS: dict[str, str] = {
    "SALES_VOUCHER":   "Sales Invoice",
    "RECEIPT_VOUCHER": "Credit Note",
    "PAYMENT_VOUCHER": "Debit Note",
    "JOURNAL_VOUCHER": "Journal Entry",
}


async def _resolve_revenue_account(db: AsyncSession, gl_code: str) -> Account:
    if not _REVENUE_GL_PATTERN.match(gl_code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "INVALID_REVENUE_GL_CODE",
                "message": (
                    "glCode must be within the Direct Income R1001XXX range. "
                    "Valid codes are R1001001 through R1001010 and their sub-codes "
                    "(e.g. R1001005001, R1001005002)."
                ),
                "glCode": gl_code,
            },
        )

    account = (
        await db.execute(select(Account).where(Account.gl_code == gl_code))
    ).scalar_one_or_none()
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{gl_code}' does not exist.",
                "glCode": gl_code,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": (
                    f"'{gl_code}' is a folder/group account. "
                    "Only postable leaf accounts can be queried as revenue ledgers."
                ),
                "glCode": gl_code,
            },
        )
    if account.nature != "REVENUE":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_REVENUE",
                "message": (
                    f"'{gl_code}' has nature='{account.nature}'. "
                    "Revenue ledger requires a REVENUE-nature GL account."
                ),
                "glCode": gl_code,
            },
        )
    return account


# ──────────────────────────────────────────────────────────────────────────────
# EP 15.3 — Revenue Ledger Header
# ──────────────────────────────────────────────────────────────────────────────
async def get_revenue_header(
    db: AsyncSession,
    *,
    gl_code: str,
) -> RevenueHeaderData:
    account = await _resolve_revenue_account(db, gl_code)

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    fy_name = fy.name if fy else "N/A"

    # Period is the current calendar month, formatted as "April 2026".
    period = date.today().strftime("%B %Y")

    ledger_name = _REVENUE_LEDGER_NAMES.get(gl_code.upper(), account.name)
    account_name = f"{ledger_name.upper()} - DIRECT INCOME"
    is_exempt = gl_code.upper() == _REVENUE_EXEMPT_GL

    return RevenueHeaderData(
        ledgerName=ledger_name,
        glAccountCode=account.gl_code,
        accountName=account_name,
        financialYear=fy_name,
        period=period,
        ledgerType="Income",
        category="Revenue - Operating Income",
        gstApplicable=not is_exempt,
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 15.4 — Revenue Ledger Data Grid (Paginated)
# ──────────────────────────────────────────────────────────────────────────────
async def get_revenue_entries(
    db: AsyncSession,
    *,
    gl_code: str,
    page: int,
    limit: int,
    from_date: date | None,
    to_date: date | None,
    entry_type: str | None,
    search: str | None,
) -> RevenueEntriesData:
    _validate_date_range(from_date, to_date)
    account = await _resolve_revenue_account(db, gl_code)

    CustomerSL = aliased(SubLedger)

    attachment_count_sq = (
        select(func.count(JournalAttachment.id))
        .where(JournalAttachment.journal_entry_id == LedgerEntry.journal_entry_id)
        .correlate(LedgerEntry)
        .scalar_subquery()
    )

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type.label("entry_type"),
            LedgerEntry.amount.label("amount"),
            LedgerEntry.running_balance.label("running_balance"),
            LedgerEntry.date.label("date"),
            LedgerEntry.state.label("state"),
            JournalEntry.voucher_number.label("voucher_number"),
            JournalEntry.voucher_type.label("voucher_type"),
            JournalEntry.narration.label("narration"),
            JournalEntry.ref_no.label("ref_no"),
            JournalEntry.source_ref_no.label("source_ref_no"),
            JournalEntry.approved_by.label("approved_by"),
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
            attachment_count_sq.label("attachments"),
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(LedgerEntry.account_id == account.id)
    )

    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)

    if entry_type:
        # Map the UI label back to the DB voucher_type value.
        ui_to_db = {
            "sales invoice": "SALES_VOUCHER",
            "credit note":   "RECEIPT_VOUCHER",
            "debit note":    "PAYMENT_VOUCHER",
            "journal entry": "JOURNAL_VOUCHER",
        }
        db_type = ui_to_db.get(entry_type.lower())
        if db_type:
            base_q = base_q.where(JournalEntry.voucher_type == db_type)

    if search:
        pattern = f"%{search}%"
        base_q = base_q.where(
            or_(
                JournalEntry.voucher_number.ilike(pattern),
                CustomerSL.name.ilike(pattern),
            )
        )

    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    rows = (
        await db.execute(
            base_q
            .order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    entries: list[RevenueEntry] = []
    for row in rows:
        is_credit = row.entry_type == "CR"
        running = row.running_balance or Decimal("0")

        # Revenue accounts carry a natural CR balance.
        balance_type = "CR" if running >= 0 else "DR"
        balance_str = f"{abs(running):.2f} {balance_type}"

        entry_type_label = _REVENUE_ENTRY_TYPE_LABELS.get(row.voucher_type, row.voucher_type)

        # Prefer the journal ref_no; fall back to source_ref_no (commercial invoice link).
        ref = row.ref_no or row.source_ref_no

        entries.append(
            RevenueEntry(
                date=row.date,
                voucher=row.voucher_number,
                entryType=entry_type_label,
                credit=f"{row.amount:.2f}" if is_credit else "-",
                debit=f"{row.amount:.2f}" if not is_credit else "-",
                balance=balance_str,
                narration=row.narration,
                refNo=ref,
                counterparty=row.customer,
                type=entry_type_label,
                approvedBy=str(row.approved_by) if row.approved_by else None,
                attachments=row.attachments or 0,
                costCenter=row.cost_center,
                customer=row.customer,
                site=row.site,
                state=row.state,
            )
        )

    return RevenueEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


# ──────────────────────────────────────────────────────────────────────────────
# EP 15.5 — Revenue Ledger Footer / Summary
# ──────────────────────────────────────────────────────────────────────────────
async def get_revenue_footer(
    db: AsyncSession,
    *,
    gl_code: str,
) -> RevenueFooterData:
    account = await _resolve_revenue_account(db, gl_code)

    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_credit"),
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_debit"),
                func.count(LedgerEntry.id).label("transaction_count"),
            ).where(LedgerEntry.account_id == account.id)
        )
    ).one()

    total_credit: Decimal = row.total_credit or Decimal("0")
    total_debit: Decimal = row.total_debit or Decimal("0")
    net_revenue = total_credit - total_debit

    count = row.transaction_count or 0
    avg = (net_revenue / count).quantize(Decimal("0.01")) if count > 0 else Decimal("0.00")

    return RevenueFooterData(
        totalCredit=f"{total_credit:.2f}",
        totalDebit=f"{total_debit:.2f}",
        netRevenue=f"{net_revenue:.2f}",
        transactionCount=count,
        avgTransactionValue=f"{avg:.2f}",
    )


# ──────────────────────────────────────────────────────────────────────────────
# Unified Internal Expense Ledger (X1001002001, X1001002002, X2001002003, X1001003001)
# Travel / Hotel / Parking / Food & Refreshment
# ──────────────────────────────────────────────────────────────────────────────

# Maps each supported GL code to its display name and parent label.
_INTERNAL_EXPENSE_GL_MAP: dict[str, tuple[str, str]] = {
    "X1001002001": ("TRAVEL EXPENSE",       "OTHER PRODUCTION COST (X1001002)"),
    "X1001002002": ("HOTEL ACCOMMODATION",  "OTHER PRODUCTION COST (X1001002)"),
    "X1001002003": ("PARKING CHARGES",      "OTHER PRODUCTION COST (X1001002)"),
    "X1001003001": ("FOOD AND REFRESHMENT", "OTHER PRODUCTION COST (X1001003)"),
}


def _fmt_inr(amount: Decimal) -> str:
    """Format amount as Indian Rupee string: ₹1,234.56"""
    return f"₹{abs(amount):,.2f}"


def _fmt_internal_balance(running: Decimal | None) -> str:
    """Format running balance as '1234.56 DR' or '1234.56 CR'."""
    val = running or Decimal("0")
    label = "DR" if val >= 0 else "CR"
    return f"{abs(val):.2f} {label}"


def _internal_expense_codes() -> list[str]:
    """Every GL code /expense/internal/{gl_code} answers: the unified internal expense
    accounts plus Branch Office Rent (EP 22) and Branch Conveyance (EP 21), which are
    served through their own ledgers."""
    return [*_INTERNAL_EXPENSE_GL_MAP, _RENT_EXPENSE_GL_CODE, _CONVEYANCE_EXPENSE_GL_CODE]


async def _resolve_internal_expense_account(db: AsyncSession, gl_code: str) -> Account:
    if gl_code not in _INTERNAL_EXPENSE_GL_MAP:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "UNSUPPORTED_GL_CODE",
                "message": (
                    f"'{gl_code}' is not a supported internal expense GL code. "
                    f"Supported codes: {', '.join(_internal_expense_codes())}."
                ),
                "glCode": gl_code,
                "supportedCodes": _internal_expense_codes(),
            },
        )

    account = (
        await db.execute(select(Account).where(Account.gl_code == gl_code))
    ).scalar_one_or_none()

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{gl_code}' does not exist in the chart of accounts.",
                "glCode": gl_code,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": f"'{gl_code}' is a folder account. Only leaf accounts accept entries.",
                "glCode": gl_code,
            },
        )
    if account.nature != "EXPENSE":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_EXPENSE",
                "message": f"'{gl_code}' has nature='{account.nature}'. Expected EXPENSE.",
                "glCode": gl_code,
            },
        )
    return account


async def get_internal_expense_header(
    db: AsyncSession,
    *,
    gl_code: str,
) -> InternalExpenseHeaderData | RentExpenseHeaderData:
    if gl_code == _RENT_EXPENSE_GL_CODE:
        return await get_rent_expense_header(db)
    if gl_code == _CONVEYANCE_EXPENSE_GL_CODE:
        # EP 21 has its own endpoints; serve the same data here so either URL works.
        return await get_conveyance_expense_header(db)

    account = await _resolve_internal_expense_account(db, gl_code)
    expense_name, parent_label = _INTERNAL_EXPENSE_GL_MAP[gl_code]

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    fy_name = fy.name if fy else "N/A"
    period = "N/A"
    if fy:
        period = f"{fy.start_date.strftime('%b %Y')} to {fy.end_date.strftime('%b %Y')}"

    # Opening balance for this account in the current financial year
    opening_balance = Decimal("0.00")
    if fy:
        ob = (
            await db.execute(
                select(AccountOpeningBalance).where(
                    AccountOpeningBalance.account_id == account.id,
                    AccountOpeningBalance.sub_ledger_id.is_(None),
                    AccountOpeningBalance.financial_year_id == fy.id,
                )
            )
        ).scalar_one_or_none()
        if ob:
            opening_balance = ob.opening_balance

    # Aggregate stats: transaction count, unique employees, period debit total, settlement count
    stats_row = (
        await db.execute(
            select(
                func.count(LedgerEntry.id).label("total_transactions"),
                func.count(func.distinct(LedgerEntry.sub_ledger_id)).label("total_employees"),
                func.coalesce(
                    func.sum(
                        case(
                            (LedgerEntry.entry_type == "DR", LedgerEntry.amount),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("period_expenses"),
                func.count(JournalEntry.source_ref_no).label("settlements"),
            )
            .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
            .where(LedgerEntry.account_id == account.id)
        )
    ).one()

    total_tx = int(stats_row.total_transactions or 0)
    total_emp = int(stats_row.total_employees or 0)
    period_expenses: Decimal = stats_row.period_expenses or Decimal("0")
    settlements = int(stats_row.settlements or 0)

    avg_per_tx = (period_expenses / total_tx).quantize(Decimal("1")) if total_tx > 0 else Decimal("0")

    return InternalExpenseHeaderData(
        expenseHeadCode=account.gl_code,
        expenseHeadName=expense_name,
        parentAccount=parent_label,
        accountType="EXPENSE - DIRECT",
        financialYear=fy_name,
        period=period,
        costCenter="All Operations",
        department="Operations",
        stats=InternalExpenseStats(
            totalTransactions=total_tx,
            employees=total_emp,
            avgPerTransaction=f"₹{int(avg_per_tx):,}",
            settlements=settlements,
        ),
        openingBalance=opening_balance,
        openingBalanceType="Debit Balance",
        periodExpenses=period_expenses,
        closingBalance=opening_balance + period_expenses,
    )


async def get_internal_expense_entries(
    db: AsyncSession,
    *,
    gl_code: str,
    page: int,
    limit: int,
    search: str | None,
    from_date: date | None,
    to_date: date | None,
    cost_center: str | None,
    status_filter: str | None = None,
) -> InternalExpenseEntriesData | RentExpenseEntriesData:
    if gl_code == _RENT_EXPENSE_GL_CODE:
        return await get_rent_expense_entries(
            db,
            page=page,
            limit=limit,
            from_date=from_date,
            to_date=to_date,
            status_filter=status_filter,
        )
    if gl_code == _CONVEYANCE_EXPENSE_GL_CODE:
        return await get_conveyance_expense_entries(
            db,
            page=page,
            limit=limit,
            from_date=from_date,
            to_date=to_date,
            entry_type_filter=None,
            cost_center=cost_center,
            employee=search,
            status_filter=status_filter,
        )

    _validate_date_range(from_date, to_date)
    account = await _resolve_internal_expense_account(db, gl_code)

    # Separate aliases for employee sub-ledger vs customer sub-ledger
    EmployeeSL = aliased(SubLedger)
    CustomerSL = aliased(SubLedger)

    # Correlated subquery: count attachments per journal entry
    attachment_count_sq = (
        select(func.count(JournalAttachment.id))
        .where(JournalAttachment.journal_entry_id == LedgerEntry.journal_entry_id)
        .correlate(LedgerEntry)
        .scalar_subquery()
    )

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type,
            LedgerEntry.amount,
            LedgerEntry.running_balance,
            LedgerEntry.date,
            LedgerEntry.state,
            JournalEntry.voucher_number,
            JournalEntry.narration,
            JournalEntry.source_ref_no.label("settlement_ref"),
            JournalEntry.approved_by,
            JournalEntry.status.label("journal_status"),
            EmployeeSL.gl_code.label("employee_gl_code"),
            EmployeeSL.name.label("employee_sl_name"),
            Employee.employee_code,
            Employee.first_name,
            Employee.last_name,
            Employee.email,
            Employee.phone,
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
            attachment_count_sq.label("attachment_count"),
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(EmployeeSL, LedgerEntry.sub_ledger_id == EmployeeSL.id)
        .outerjoin(
            Employee,
            and_(
                EmployeeSL.entity_type == "EMPLOYEE",
                cast(EmployeeSL.entity_id, Integer) == Employee.id,
            ),
        )
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(LedgerEntry.account_id == account.id)
    )

    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)
    if cost_center:
        base_q = base_q.where(CostCenter.name.ilike(f"%{cost_center.strip()}%"))
    if search:
        term = f"%{search.strip()}%"
        base_q = base_q.where(
            or_(
                JournalEntry.voucher_number.ilike(term),
                JournalEntry.narration.ilike(term),
                JournalEntry.source_ref_no.ilike(term),
                EmployeeSL.name.ilike(term),
                Employee.first_name.ilike(term),
                Employee.last_name.ilike(term),
                Site.name.ilike(term),
                CustomerSL.name.ilike(term),
            )
        )

    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    rows = (
        await db.execute(
            base_q
            .order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    entries: list[InternalExpenseEntry] = []
    for row in rows:
        is_dr = row.entry_type == "DR"

        # Build employee object when a sub-ledger is linked
        employee_obj: InternalExpenseEmployee | None = None
        if row.employee_gl_code:
            emp_name = (
                f"{row.first_name} {row.last_name}".strip()
                if row.first_name
                else (row.employee_sl_name or "-")
            )
            emp_id = row.employee_code or row.employee_gl_code
            employee_obj = InternalExpenseEmployee(
                name=emp_name,
                id=emp_id,
                glCode=row.employee_gl_code,
                email=row.email,
                phone=row.phone,
            )

        if row.journal_status == "POSTED":
            display_status = "posted"
        elif row.journal_status == "APPROVED":
            display_status = "approved"
        else:
            display_status = "draft"

        entries.append(
            InternalExpenseEntry(
                date=row.date,
                voucherNo=row.voucher_number,
                entryType="expense" if is_dr else "credit",
                debit=row.amount if is_dr else None,
                credit=row.amount if not is_dr else None,
                balance=_fmt_internal_balance(row.running_balance),
                narration=row.narration,
                settlementRef=row.settlement_ref,
                employee=employee_obj,
                glAccount=row.employee_gl_code,
                costCenter=row.cost_center or "-",
                customer=row.customer or "-",
                site=row.site or "-",
                state=row.state or "-",
                approvedBy=str(row.approved_by) if row.approved_by else "-",
                attachments=int(row.attachment_count or 0),
                status=display_status,
                rowType="normal",
            )
        )

    return InternalExpenseEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


async def get_internal_expense_footer(
    db: AsyncSession,
    *,
    gl_code: str,
    from_date: date | None = None,
    to_date: date | None = None,
    cost_center: str | None = None,
    site: str | None = None,
    status_filter: str | None = None,
) -> InternalExpenseFooterData | RentExpenseFooterData:
    if gl_code == _RENT_EXPENSE_GL_CODE:
        return await get_rent_expense_footer(
            db,
            from_date=from_date,
            to_date=to_date,
            cost_center=cost_center,
            site=site,
            status_filter=status_filter,
        )
    if gl_code == _CONVEYANCE_EXPENSE_GL_CODE:
        return await get_conveyance_expense_footer(
            db,
            from_date=from_date,
            to_date=to_date,
            cost_center=cost_center,
            employee=None,
            status_filter=status_filter,
        )

    account = await _resolve_internal_expense_account(db, gl_code)

    row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(
                        case(
                            (LedgerEntry.entry_type == "DR", LedgerEntry.amount),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(
                        case(
                            (LedgerEntry.entry_type == "CR", LedgerEntry.amount),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("total_credit"),
            )
            .where(LedgerEntry.account_id == account.id)
        )
    ).one()

    total_debit: Decimal = row.total_debit or Decimal("0")
    total_credit: Decimal = row.total_credit or Decimal("0")
    net = total_debit - total_credit
    balance_label = "DR" if net >= 0 else "CR"

    return InternalExpenseFooterData(
        totalDebit=_fmt_inr(total_debit),
        totalCredit=_fmt_inr(total_credit),
        closingBalance=f"₹{abs(net):,.2f} {balance_label}",
    )


# ──────────────────────────────────────────────────────────────────────────────
# Rent Expense Ledger (X2001002002) — EP 22
# Served through the Unified Internal Expense route family (/expense/internal/{gl_code}/*)
# ──────────────────────────────────────────────────────────────────────────────

_RENT_EXPENSE_GL_CODE = "X2001002002"


def _rent_expense_status(journal_status: str, is_reversal: bool) -> str:
    """DR increases expense (rent voucher posted); CR decreases it (reversal/adjustment)."""
    if is_reversal:
        return "Reversed"
    if journal_status == "POSTED":
        return "Posted"
    if journal_status == "APPROVED":
        return "Approved"
    return "Draft"


async def _resolve_rent_expense_account(db: AsyncSession) -> Account:
    account = (
        await db.execute(select(Account).where(Account.gl_code == _RENT_EXPENSE_GL_CODE))
    ).scalar_one_or_none()

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{_RENT_EXPENSE_GL_CODE}' does not exist in the chart of accounts.",
                "glCode": _RENT_EXPENSE_GL_CODE,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": (
                    f"'{_RENT_EXPENSE_GL_CODE}' is a folder account. "
                    "Only postable leaf accounts are supported for rent expense reporting."
                ),
                "glCode": _RENT_EXPENSE_GL_CODE,
            },
        )
    if account.nature != "EXPENSE":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_EXPENSE",
                "message": (
                    f"'{_RENT_EXPENSE_GL_CODE}' has nature='{account.nature}'. "
                    "Rent expense reporting requires an EXPENSE-nature GL account."
                ),
                "glCode": _RENT_EXPENSE_GL_CODE,
            },
        )
    return account


async def _get_rent_expense_opening_balance(
    db: AsyncSession, account_id: int, fy: FinancialYear | None
) -> tuple[Decimal, str]:
    """Returns (opening_balance, balance_type) where balance_type is 'DEBIT' or 'CREDIT'."""
    if fy is None:
        return Decimal("0.00"), "DEBIT"
    ob = (
        await db.execute(
            select(AccountOpeningBalance).where(
                AccountOpeningBalance.account_id == account_id,
                AccountOpeningBalance.sub_ledger_id.is_(None),
                AccountOpeningBalance.financial_year_id == fy.id,
            )
        )
    ).scalar_one_or_none()
    if ob is None:
        return Decimal("0.00"), "DEBIT"
    return ob.opening_balance, ob.balance_type


async def get_rent_expense_header(db: AsyncSession) -> RentExpenseHeaderData:
    account = await _resolve_rent_expense_account(db)

    parent_name = "Branch Management"
    parent_code = "X2001"
    if account.parent_id is not None:
        parent = (
            await db.execute(select(Account).where(Account.id == account.parent_id))
        ).scalar_one_or_none()
        if parent:
            parent_name = parent.name
            parent_code = parent.gl_code

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    fy_name = fy.name if fy else "N/A"

    period = "N/A"
    if fy:
        period_end = min(date.today(), fy.end_date)
        period = f"{fy.start_date.strftime('%d-%b-%Y')} to {period_end.strftime('%d-%b-%Y')}"

    opening_balance, opening_balance_type = await _get_rent_expense_opening_balance(db, account.id, fy)

    stats_row = (
        await db.execute(
            select(
                func.count(LedgerEntry.id).label("total_transactions"),
                func.count(case((LedgerEntry.entry_type == "CR", 1))).label("settlements"),
                func.count(func.distinct(JournalEntry.site_id)).label("sites_utilized"),
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_credit"),
            )
            .select_from(LedgerEntry)
            .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
            .where(LedgerEntry.account_id == account.id)
        )
    ).one()

    total_tx = int(stats_row.total_transactions or 0)
    total_debit: Decimal = stats_row.total_debit or Decimal("0")
    total_credit: Decimal = stats_row.total_credit or Decimal("0")
    period_expenses = total_debit - total_credit
    avg_per_tx = (period_expenses / total_tx) if total_tx > 0 else Decimal("0")

    return RentExpenseHeaderData(
        glCode=account.gl_code,
        ledgerName=account.name.upper(),
        parentAccount=parent_name.upper(),
        parentCode=parent_code,
        accountCategory=account.nature,
        accountType="Operating Expense",
        debitCreditNature="DEBIT",
        financialYear=fy_name,
        period=period,
        costCenter="All Cost Centers",
        department="Operations & Property Management",
        openingBalance=opening_balance,
        openingBalanceType="Debit Balance" if opening_balance_type == "DEBIT" else "Credit Balance",
        periodExpenses=period_expenses,
        closingBalance=opening_balance + period_expenses,
        stats=RentExpenseStats(
            totalTransactions=total_tx,
            settlements=int(stats_row.settlements or 0),
            avgPerTransaction=f"₹{avg_per_tx:,.2f}",
            sitesUtilized=int(stats_row.sites_utilized or 0),
        ),
    )


async def get_rent_expense_entries(
    db: AsyncSession,
    *,
    page: int,
    limit: int,
    from_date: date | None,
    to_date: date | None,
    status_filter: str | None,
) -> RentExpenseEntriesData:
    _validate_date_range(from_date, to_date)
    account = await _resolve_rent_expense_account(db)

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()

    VendorSL = aliased(SubLedger)
    CustomerSL = aliased(SubLedger)

    attachment_url_sq = (
        select(JournalAttachment.file_url)
        .where(JournalAttachment.journal_entry_id == LedgerEntry.journal_entry_id)
        .order_by(JournalAttachment.id.asc())
        .limit(1)
        .correlate(LedgerEntry)
        .scalar_subquery()
    )

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type,
            LedgerEntry.amount,
            LedgerEntry.running_balance,
            LedgerEntry.date,
            LedgerEntry.state,
            JournalEntry.voucher_number,
            JournalEntry.narration,
            JournalEntry.source_ref_no.label("claim_id"),
            JournalEntry.approved_by,
            JournalEntry.status.label("journal_status"),
            JournalEntry.is_reversal,
            VendorSL.gl_code.label("vendor_gl_code"),
            VendorSL.name.label("vendor_name"),
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
            attachment_url_sq.label("attachment_url"),
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(
            VendorSL,
            and_(LedgerEntry.sub_ledger_id == VendorSL.id, VendorSL.entity_type == "VENDOR"),
        )
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(LedgerEntry.account_id == account.id)
    )

    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)

    status_norm = (status_filter or "all").lower()
    if status_norm == "posted":
        base_q = base_q.where(JournalEntry.status == "POSTED", JournalEntry.is_reversal.is_(False))
    elif status_norm == "approved":
        base_q = base_q.where(JournalEntry.status == "APPROVED", JournalEntry.is_reversal.is_(False))
    elif status_norm == "reversed":
        base_q = base_q.where(JournalEntry.is_reversal.is_(True))

    total: int = await db.scalar(select(func.count()).select_from(base_q.subquery())) or 0

    show_opening = page == 1 and fy is not None
    actual_limit = (limit - 1) if show_opening else limit
    actual_offset = (page - 1) * limit if page > 1 else 0

    rows = (
        await db.execute(
            base_q.order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset(actual_offset)
            .limit(max(actual_limit, 0))
        )
    ).all()

    entries: list[RentExpenseEntry] = []

    if show_opening:
        opening_balance, opening_balance_type = await _get_rent_expense_opening_balance(db, account.id, fy)
        entries.append(
            RentExpenseEntry(
                id="exp-row-001",
                date=fy.start_date,
                voucherNo=f"OB-{fy.start_date.year}",
                voucherLink=None,
                entryType="opening",
                debit=opening_balance if opening_balance_type == "DEBIT" else None,
                credit=opening_balance if opening_balance_type == "CREDIT" else None,
                balance=opening_balance,
                balanceType="DR" if opening_balance_type == "DEBIT" else "CR",
                narration=f"Opening Balance B/F FY {fy.name}",
                claimId="-",
                vendor=RentExpenseVendor(name="System", id=""),
                period=fy.start_date.strftime("%b-%y"),
                counterparty="-",
                approvedBy="System",
                attachmentBundleUrl=None,
                costCenter="All",
                customer="-",
                site="-",
                state="-",
                status="Posted",
                rowType="opening",
            )
        )

    for row in rows:
        is_dr = row.entry_type == "DR"

        vendor_obj: RentExpenseVendor | None = None
        if row.vendor_gl_code:
            vendor_obj = RentExpenseVendor(name=row.vendor_name or "-", id=row.vendor_gl_code)

        counterparty = (
            f"{row.vendor_gl_code} - {row.vendor_name}"
            if row.vendor_gl_code and row.vendor_name
            else "-"
        )

        running = row.running_balance or Decimal("0")

        entries.append(
            RentExpenseEntry(
                id=str(row.entry_id),
                date=row.date,
                voucherNo=row.voucher_number,
                voucherLink=None,
                entryType="Expense" if is_dr else "Settlement",
                debit=row.amount if is_dr else None,
                credit=None if is_dr else row.amount,
                balance=abs(running),
                balanceType="DR" if running >= 0 else "CR",
                narration=row.narration,
                claimId=row.claim_id or "-",
                vendor=vendor_obj,
                period=row.date.strftime("%b-%y") if row.date else None,
                counterparty=counterparty,
                approvedBy=str(row.approved_by) if row.approved_by else "-",
                attachmentBundleUrl=row.attachment_url,
                costCenter=row.cost_center or "Unmapped",
                customer=row.customer or "-",
                site=row.site or "-",
                state=row.state or "-",
                status=_rent_expense_status(row.journal_status, row.is_reversal),
                rowType="normal",
            )
        )

    return RentExpenseEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


async def get_rent_expense_footer(
    db: AsyncSession,
    *,
    from_date: date | None,
    to_date: date | None,
    cost_center: str | None,
    site: str | None,
    status_filter: str | None,
) -> RentExpenseFooterData:
    _validate_date_range(from_date, to_date)
    account = await _resolve_rent_expense_account(db)

    base_q = (
        select(
            func.coalesce(
                func.sum(case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))),
                Decimal("0"),
            ).label("total_debit"),
            func.coalesce(
                func.sum(case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))),
                Decimal("0"),
            ).label("total_credit"),
            func.count(case((LedgerEntry.entry_type == "DR", 1))).label("vouchers_processed"),
            func.count(case((LedgerEntry.entry_type == "CR", 1))).label("reversals"),
        )
        .select_from(LedgerEntry)
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(LedgerEntry.account_id == account.id)
    )

    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)
    if cost_center:
        base_q = base_q.where(CostCenter.code.ilike(f"%{cost_center.strip()}%"))
    if site:
        base_q = base_q.where(Site.name.ilike(f"%{site.strip()}%"))

    status_norm = (status_filter or "all").lower()
    if status_norm == "posted":
        base_q = base_q.where(JournalEntry.status == "POSTED", JournalEntry.is_reversal.is_(False))
    elif status_norm == "approved":
        base_q = base_q.where(JournalEntry.status == "APPROVED", JournalEntry.is_reversal.is_(False))
    elif status_norm == "reversed":
        base_q = base_q.where(JournalEntry.is_reversal.is_(True))

    row = (await db.execute(base_q)).one()

    total_debit: Decimal = row.total_debit or Decimal("0")
    total_credit: Decimal = row.total_credit or Decimal("0")
    net = total_debit - total_credit
    balance_label = "DR" if net >= 0 else "CR"

    return RentExpenseFooterData(
        totalDebit=total_debit,
        totalCredit=total_credit,
        netExpenseAmount=net,
        closingBalance=f"₹{abs(net):,.2f} {balance_label}",
        totalVouchersProcessed=int(row.vouchers_processed or 0),
        totalReversals=int(row.reversals or 0),
    )


# ──────────────────────────────────────────────────────────────────────────────
# HK Materials Expense Ledger (X1001004001) — EP 18
# ──────────────────────────────────────────────────────────────────────────────

_HK_MATERIALS_GL_CODE = "X1001004001"


def _hk_entry_type(voucher_type: str | None, is_reversal: bool) -> str:
    if is_reversal:
        return "Reversal"
    if voucher_type == "PURCHASE_VOUCHER":
        return "Expense"
    return "Journal"


def _hk_voucher_type_display(voucher_type: str | None) -> str:
    return {
        "PURCHASE_VOUCHER": "Purchase Voucher",
        "JOURNAL_VOUCHER":  "Journal Voucher",
        "PAYMENT_VOUCHER":  "Payment Voucher",
        "RECEIPT_VOUCHER":  "Receipt Voucher",
        "SALES_VOUCHER":    "Sales Voucher",
    }.get(voucher_type or "", "Journal Voucher")


async def _resolve_hk_materials_account(db: AsyncSession) -> Account:
    account = (
        await db.execute(select(Account).where(Account.gl_code == _HK_MATERIALS_GL_CODE))
    ).scalar_one_or_none()

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{_HK_MATERIALS_GL_CODE}' does not exist.",
                "glCode": _HK_MATERIALS_GL_CODE,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": (
                    f"'{_HK_MATERIALS_GL_CODE}' is a folder account. "
                    "Only postable leaf accounts are supported."
                ),
                "glCode": _HK_MATERIALS_GL_CODE,
            },
        )
    if account.nature != "EXPENSE":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_EXPENSE",
                "message": (
                    f"'{_HK_MATERIALS_GL_CODE}' has nature='{account.nature}'. "
                    "Expected EXPENSE."
                ),
                "glCode": _HK_MATERIALS_GL_CODE,
            },
        )
    return account


async def get_hk_materials_header(db: AsyncSession) -> HkMaterialsHeaderData:
    account = await _resolve_hk_materials_account(db)

    parent = None
    if account.parent_id:
        parent = (
            await db.execute(select(Account).where(Account.id == account.parent_id))
        ).scalar_one_or_none()
    parent_name = parent.name.upper() if parent else "DIRECT EXPENSES"

    agg = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_credit"),
                func.count(LedgerEntry.id).label("tx_count"),
            ).where(LedgerEntry.account_id == account.id)
        )
    ).one()

    total_debit: Decimal = agg.total_debit or Decimal("0")
    total_credit: Decimal = agg.total_credit or Decimal("0")
    net = total_debit - total_credit
    balance_type = "DR" if net >= 0 else "CR"
    tx_count = int(agg.tx_count or 0)

    def _fmt_summary(amount: Decimal) -> str:
        return f"₹{int(abs(amount)):,}"

    return HkMaterialsHeaderData(
        accountCode=account.gl_code,
        accountName=account.name,
        accountType="Expense Account",
        category="Direct Expenses",
        parentAccount=parent_name,
        currentBalance=f"{abs(net):.2f} {balance_type}",
        summary=HkMaterialsSummary(
            totalExpenses=_fmt_summary(total_debit),
            totalReversals=_fmt_summary(total_credit),
            netExpense=_fmt_summary(net),
            transactionCount=tx_count,
        ),
    )


async def get_hk_materials_entries(
    db: AsyncSession,
    *,
    page: int,
    limit: int,
    search: str | None,
    from_date: date | None,
    to_date: date | None,
    entry_type: str | None,
    vendor_name: str | None,
) -> HkMaterialsEntriesData:
    _validate_date_range(from_date, to_date)
    account = await _resolve_hk_materials_account(db)

    VendorSL = aliased(SubLedger)
    CustomerSL = aliased(SubLedger)

    base_q = (
        select(
            LedgerEntry.entry_type,
            LedgerEntry.amount,
            LedgerEntry.running_balance,
            LedgerEntry.date,
            LedgerEntry.state,
            JournalEntry.voucher_number,
            JournalEntry.voucher_type,
            JournalEntry.narration,
            JournalEntry.source_ref_no.label("invoice_number"),
            JournalEntry.is_reversal,
            VendorSL.name.label("vendor_name"),
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(VendorSL, LedgerEntry.sub_ledger_id == VendorSL.id)
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(LedgerEntry.account_id == account.id)
    )

    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)

    if entry_type:
        et = entry_type.strip().lower()
        if et == "expense":
            base_q = base_q.where(
                JournalEntry.voucher_type == "PURCHASE_VOUCHER",
                JournalEntry.is_reversal.is_(False),
            )
        elif et == "reversal":
            base_q = base_q.where(JournalEntry.is_reversal.is_(True))
        elif et == "journal":
            base_q = base_q.where(JournalEntry.voucher_type == "JOURNAL_VOUCHER")

    if vendor_name:
        base_q = base_q.where(VendorSL.name.ilike(f"%{vendor_name.strip()}%"))

    if search:
        term = f"%{search.strip()}%"
        base_q = base_q.where(
            or_(
                JournalEntry.voucher_number.ilike(term),
                JournalEntry.narration.ilike(term),
                JournalEntry.source_ref_no.ilike(term),
                VendorSL.name.ilike(term),
                CustomerSL.name.ilike(term),
                Site.name.ilike(term),
                LedgerEntry.state.ilike(term),
                CostCenter.name.ilike(term),
            )
        )

    total: int = await db.scalar(select(func.count()).select_from(base_q.subquery())) or 0

    rows = (
        await db.execute(
            base_q
            .order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    # Totals computed over all matched rows (not just the current page)
    totals_row = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))),
                    Decimal("0"),
                ).label("total_credit"),
            ).select_from(base_q.subquery())
        )
    ).one()

    total_debit: Decimal = totals_row.total_debit or Decimal("0")
    total_credit: Decimal = totals_row.total_credit or Decimal("0")
    net = total_debit - total_credit
    balance_label = "DR" if net >= 0 else "CR"

    entries: list[HkMaterialsEntry] = []
    for row in rows:
        is_dr = row.entry_type == "DR"
        vendor = row.vendor_name

        if vendor:
            particulars = f"To {vendor}" if is_dr else f"By {vendor}"
        else:
            particulars = row.narration or "-"

        entries.append(
            HkMaterialsEntry(
                date=row.date,
                voucherNo=row.voucher_number,
                entryType=_hk_entry_type(row.voucher_type, bool(row.is_reversal)),
                particulars=particulars,
                voucherType=_hk_voucher_type_display(row.voucher_type),
                debit=row.amount if is_dr else None,
                credit=row.amount if not is_dr else None,
                balance=_format_expense_running_balance(row.running_balance),
                vendorName=vendor,
                invoiceNumber=row.invoice_number,
                costCenter=row.cost_center or "-",
                customer=row.customer or "-",
                site=row.site or "-",
                state=row.state or "-",
            )
        )

    return HkMaterialsEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
        totals=HkMaterialsTotals(
            totalDebit=f"{total_debit:.2f}",
            totalCredit=f"{total_credit:.2f}",
            closingBalance=f"{abs(net):.2f} {balance_label}",
        ),
    )


# ──────────────────────────────────────────────────────────────────────────────
# Salary & Wages Expense Ledger (X2001001001) — EP 19
# ──────────────────────────────────────────────────────────────────────────────

_SALARY_WAGES_GL = "X2001001001"


async def _resolve_salary_wages_account(db: AsyncSession) -> Account:
    """Fetch and validate the Salary & Wages Direct Expense account."""
    account = (
        await db.execute(select(Account).where(Account.gl_code == _SALARY_WAGES_GL))
    ).scalar_one_or_none()

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{_SALARY_WAGES_GL}' does not exist in the chart of accounts.",
                "glCode": _SALARY_WAGES_GL,
            },
        )
    return account


async def get_salary_wages_header(db: AsyncSession) -> SalaryWagesHeaderData:
    account = await _resolve_salary_wages_account(db)

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    fy_name = fy.name if fy else "N/A"

    opening_balance: Decimal | None = None
    if fy:
        ob = (
            await db.execute(
                select(AccountOpeningBalance).where(
                    AccountOpeningBalance.account_id == account.id,
                    AccountOpeningBalance.sub_ledger_id.is_(None),
                    AccountOpeningBalance.financial_year_id == fy.id,
                )
            )
        ).scalar_one_or_none()
        if ob:
            opening_balance = ob.opening_balance

    return SalaryWagesHeaderData(
        accountCode=account.gl_code,
        accountName="Salary & Wages Expense Ledger",
        subText="Salary & Wages",
        accountType="Expense Account",
        financialYear=fy_name,
        openingBalance=opening_balance,
    )


async def get_salary_wages_entries(
    db: AsyncSession,
    *,
    page: int,
    limit: int,
    department: str | None,
    cost_center: str | None,
    start_date: date | None,
    end_date: date | None,
) -> SalaryWagesEntriesData:
    _validate_date_range(start_date, end_date)
    account = await _resolve_salary_wages_account(db)

    CounterpartyAccount = aliased(Account)
    EmployeeSL = aliased(SubLedger)
    CustomerSL = aliased(SubLedger)

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type,
            LedgerEntry.amount,
            LedgerEntry.running_balance,
            LedgerEntry.date,
            LedgerEntry.state,
            JournalEntry.voucher_number,
            JournalEntry.voucher_type,
            JournalEntry.narration,
            JournalEntry.approved_by,
            CounterpartyAccount.gl_code.label("counterparty_gl"),
            CounterpartyAccount.name.label("counterparty_name"),
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
            Employee.department,
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(CounterpartyAccount, LedgerEntry.counterparty_account_id == CounterpartyAccount.id)
        .outerjoin(EmployeeSL, LedgerEntry.sub_ledger_id == EmployeeSL.id)
        .outerjoin(
            Employee,
            and_(
                EmployeeSL.entity_type == "EMPLOYEE",
                cast(EmployeeSL.entity_id, Integer) == Employee.id,
            ),
        )
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(LedgerEntry.account_id == account.id)
    )

    if start_date:
        base_q = base_q.where(LedgerEntry.date >= start_date)
    if end_date:
        base_q = base_q.where(LedgerEntry.date <= end_date)
    if department:
        base_q = base_q.where(Employee.department.ilike(f"%{department}%"))
    if cost_center:
        base_q = base_q.where(CostCenter.name.ilike(f"%{cost_center}%"))

    total: int = await db.scalar(
        select(func.count()).select_from(base_q.subquery())
    ) or 0

    rows = (
        await db.execute(
            base_q
            .order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()

    entries: list[SalaryWagesEntry] = []
    for idx, row in enumerate(rows, start=(page - 1) * limit + 1):
        is_dr = row.entry_type == "DR"

        counterparty: str | None = None
        if row.counterparty_gl and row.counterparty_name:
            counterparty = f"{row.counterparty_name} ({row.counterparty_gl})"

        # Payment vouchers go out via bank; journal vouchers are internal bookings
        payment_mode: str | None = "Bank Transfer" if row.voucher_type == "PAYMENT_VOUCHER" else None

        running = row.running_balance or Decimal("0")
        balance_label = "DR" if running >= 0 else "CR"

        entries.append(
            SalaryWagesEntry(
                srNo=idx,
                date=row.date,
                voucherType="Journal Voucher" if row.voucher_type == "JOURNAL_VOUCHER" else "Payment Voucher",
                voucherNo=row.voucher_number,
                costCenter=row.cost_center,
                department=row.department,
                customer=row.customer,
                site=row.site,
                state=row.state,
                counterpartyLedger=counterparty,
                approvedBy=str(row.approved_by) if row.approved_by else None,
                paymentMode=payment_mode,
                narration=row.narration,
                debit=row.amount if is_dr else None,
                credit=None if is_dr else row.amount,
                balanceFormatted=f"{abs(running):.2f} {balance_label}",
            )
        )

    return SalaryWagesEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


async def get_salary_wages_footer(db: AsyncSession) -> SalaryWagesFooterData:
    account = await _resolve_salary_wages_account(db)

    row = (
        await db.execute(
            select(
                func.count(LedgerEntry.id).label("total_transactions"),
                func.coalesce(
                    func.sum(
                        case(
                            (LedgerEntry.entry_type == "DR", LedgerEntry.amount),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(
                        case(
                            (LedgerEntry.entry_type == "CR", LedgerEntry.amount),
                            else_=Decimal("0"),
                        )
                    ),
                    Decimal("0"),
                ).label("total_credit"),
            )
            .where(LedgerEntry.account_id == account.id)
        )
    ).one()

    total_debit: Decimal = row.total_debit or Decimal("0")
    total_credit: Decimal = row.total_credit or Decimal("0")
    total_tx: int = int(row.total_transactions or 0)

    # Expense accounts carry a debit balance (DR increases the expense)
    net = total_debit - total_credit
    balance_label = "DR" if net >= 0 else "CR"

    return SalaryWagesFooterData(
        closingBalance=f"{abs(net):,.2f} {balance_label}",
        totalTransactions=total_tx,
        totalExpense=str(int(total_debit)),
        totalCredit=f"₹ {int(total_credit):,}",
    )


# ──────────────────────────────────────────────────────────────────────────────
# Conveyance Expense Ledger (X2001003) — EP 21
# ──────────────────────────────────────────────────────────────────────────────

_CONVEYANCE_EXPENSE_GL_CODE = "X2001003"


def _conveyance_expense_status(journal_status: str, is_reversal: bool) -> str:
    """DR increases expense (claim approved); CR decreases it (reversal/correction)."""
    if is_reversal:
        return "Reversed"
    return "Posted" if journal_status == "POSTED" else "Draft"


async def _resolve_conveyance_expense_account(db: AsyncSession) -> Account:
    account = (
        await db.execute(select(Account).where(Account.gl_code == _CONVEYANCE_EXPENSE_GL_CODE))
    ).scalar_one_or_none()

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "GL_NOT_FOUND",
                "message": f"GL account '{_CONVEYANCE_EXPENSE_GL_CODE}' does not exist in the chart of accounts.",
                "glCode": _CONVEYANCE_EXPENSE_GL_CODE,
            },
        )
    if not account.is_leaf:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_POSTABLE",
                "message": (
                    f"'{_CONVEYANCE_EXPENSE_GL_CODE}' is a folder account. "
                    "Only postable leaf accounts are supported for conveyance expense reporting."
                ),
                "glCode": _CONVEYANCE_EXPENSE_GL_CODE,
            },
        )
    if account.nature != "EXPENSE":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_NOT_EXPENSE",
                "message": (
                    f"'{_CONVEYANCE_EXPENSE_GL_CODE}' has nature='{account.nature}'. "
                    "Conveyance expense reporting requires an EXPENSE-nature GL account."
                ),
                "glCode": _CONVEYANCE_EXPENSE_GL_CODE,
            },
        )
    return account


async def _get_conveyance_expense_opening_balance(
    db: AsyncSession, account_id: int, fy: FinancialYear | None
) -> tuple[Decimal, str]:
    """Returns (opening_balance, balance_type) where balance_type is 'DEBIT' or 'CREDIT'."""
    if fy is None:
        return Decimal("0.00"), "DEBIT"
    ob = (
        await db.execute(
            select(AccountOpeningBalance).where(
                AccountOpeningBalance.account_id == account_id,
                AccountOpeningBalance.sub_ledger_id.is_(None),
                AccountOpeningBalance.financial_year_id == fy.id,
            )
        )
    ).scalar_one_or_none()
    if ob is None:
        return Decimal("0.00"), "DEBIT"
    return ob.opening_balance, ob.balance_type


async def get_conveyance_expense_header(db: AsyncSession) -> ConveyanceExpenseHeaderData:
    account = await _resolve_conveyance_expense_account(db)

    parent_name = "Branch Management"
    parent_code = "X2001"
    if account.parent_id is not None:
        parent = (
            await db.execute(select(Account).where(Account.id == account.parent_id))
        ).scalar_one_or_none()
        if parent:
            parent_name = parent.name
            parent_code = parent.gl_code

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()
    fy_name = fy.name if fy else "N/A"

    period = "N/A"
    if fy:
        period_end = min(date.today(), fy.end_date)
        period = f"{fy.start_date.strftime('%d-%b-%Y')} to {period_end.strftime('%d-%b-%Y')}"

    opening_balance, opening_balance_type = await _get_conveyance_expense_opening_balance(db, account.id, fy)

    stats_row = (
        await db.execute(
            select(
                func.count(LedgerEntry.id).label("total_transactions"),
                func.count(case((LedgerEntry.entry_type == "CR", 1))).label("settlements"),
                func.count(func.distinct(LedgerEntry.sub_ledger_id)).label("employees_utilized"),
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_debit"),
                func.coalesce(
                    func.sum(
                        case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))
                    ),
                    Decimal("0"),
                ).label("total_credit"),
            ).where(LedgerEntry.account_id == account.id)
        )
    ).one()

    total_tx = int(stats_row.total_transactions or 0)
    total_debit: Decimal = stats_row.total_debit or Decimal("0")
    total_credit: Decimal = stats_row.total_credit or Decimal("0")
    period_expenses = total_debit - total_credit
    avg_per_tx = (period_expenses / total_tx) if total_tx > 0 else Decimal("0")

    return ConveyanceExpenseHeaderData(
        glCode=account.gl_code,
        ledgerName=account.name,
        parentAccount=parent_name,
        parentCode=parent_code,
        accountCategory=account.nature,
        accountType="Operating Expense",
        debitCreditNature="DEBIT",
        financialYear=fy_name,
        period=period,
        costCenter="All Cost Centers",
        department="Operations & Field Work",
        openingBalance=opening_balance,
        openingBalanceType="Debit Balance" if opening_balance_type == "DEBIT" else "Credit Balance",
        periodExpenses=period_expenses,
        closingBalance=opening_balance + period_expenses,
        stats=ConveyanceExpenseStats(
            totalTransactions=total_tx,
            settlements=int(stats_row.settlements or 0),
            avgPerTransaction=f"₹{avg_per_tx:,.2f}",
            employeesUtilized=int(stats_row.employees_utilized or 0),
        ),
    )


async def get_conveyance_expense_entries(
    db: AsyncSession,
    *,
    page: int,
    limit: int,
    from_date: date | None,
    to_date: date | None,
    entry_type_filter: str | None,
    cost_center: str | None,
    employee: str | None,
    status_filter: str | None,
) -> ConveyanceExpenseEntriesData:
    _validate_date_range(from_date, to_date)
    account = await _resolve_conveyance_expense_account(db)

    fy = (
        await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))
    ).scalar_one_or_none()

    EmployeeSL = aliased(SubLedger)
    CustomerSL = aliased(SubLedger)
    CounterpartyAccount = aliased(Account)

    attachment_url_sq = (
        select(JournalAttachment.file_url)
        .where(JournalAttachment.journal_entry_id == LedgerEntry.journal_entry_id)
        .order_by(JournalAttachment.id.asc())
        .limit(1)
        .correlate(LedgerEntry)
        .scalar_subquery()
    )

    base_q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.entry_type,
            LedgerEntry.amount,
            LedgerEntry.running_balance,
            LedgerEntry.date,
            LedgerEntry.state,
            JournalEntry.voucher_number,
            JournalEntry.narration,
            JournalEntry.source_ref_no.label("claim_id"),
            JournalEntry.approved_by,
            JournalEntry.status.label("journal_status"),
            JournalEntry.is_reversal,
            EmployeeSL.gl_code.label("employee_gl_code"),
            EmployeeSL.name.label("employee_sl_name"),
            Employee.employee_code,
            Employee.first_name,
            Employee.last_name,
            CounterpartyAccount.gl_code.label("counterparty_gl"),
            CounterpartyAccount.name.label("counterparty_name"),
            CustomerSL.name.label("customer"),
            Site.name.label("site"),
            CostCenter.name.label("cost_center"),
            attachment_url_sq.label("attachment_url"),
        )
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(EmployeeSL, LedgerEntry.sub_ledger_id == EmployeeSL.id)
        .outerjoin(
            Employee,
            and_(
                EmployeeSL.entity_type == "EMPLOYEE",
                cast(EmployeeSL.entity_id, Integer) == Employee.id,
            ),
        )
        .outerjoin(CounterpartyAccount, LedgerEntry.counterparty_account_id == CounterpartyAccount.id)
        .outerjoin(CustomerSL, JournalEntry.customer_id == CustomerSL.id)
        .outerjoin(Site, JournalEntry.site_id == Site.id)
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(LedgerEntry.account_id == account.id)
    )

    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)
    if cost_center:
        base_q = base_q.where(CostCenter.code.ilike(f"%{cost_center.strip()}%"))
    if employee:
        term = f"%{employee.strip()}%"
        base_q = base_q.where(
            or_(
                Employee.employee_code.ilike(term),
                Employee.first_name.ilike(term),
                Employee.last_name.ilike(term),
                EmployeeSL.name.ilike(term),
            )
        )

    entry_type_norm = (entry_type_filter or "all").lower()
    if entry_type_norm == "expense":
        base_q = base_q.where(LedgerEntry.entry_type == "DR")
    elif entry_type_norm == "settlement":
        base_q = base_q.where(LedgerEntry.entry_type == "CR")
    elif entry_type_norm == "opening":
        # The opening row is synthetic (below) — no real ledger row matches it.
        base_q = base_q.where(LedgerEntry.id.is_(None))

    status_norm = (status_filter or "all").lower()
    if status_norm == "posted":
        base_q = base_q.where(JournalEntry.status == "POSTED", JournalEntry.is_reversal.is_(False))
    elif status_norm == "reversed":
        base_q = base_q.where(JournalEntry.is_reversal.is_(True))

    total: int = await db.scalar(select(func.count()).select_from(base_q.subquery())) or 0

    show_opening = page == 1 and fy is not None and entry_type_norm in ("all", "opening")
    actual_limit = (limit - 1) if show_opening else limit
    actual_offset = (page - 1) * limit if page > 1 else 0

    rows = (
        await db.execute(
            base_q.order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc())
            .offset(actual_offset)
            .limit(max(actual_limit, 0))
        )
    ).all()

    entries: list[ConveyanceExpenseEntry] = []

    if show_opening:
        opening_balance, opening_balance_type = await _get_conveyance_expense_opening_balance(db, account.id, fy)
        entries.append(
            ConveyanceExpenseEntry(
                id="exp-row-001",
                date=fy.start_date,
                voucherNo=f"OB-{fy.start_date.year}",
                voucherLink=None,
                entryType="opening",
                debit=opening_balance if opening_balance_type == "DEBIT" else None,
                credit=opening_balance if opening_balance_type == "CREDIT" else None,
                balance=opening_balance,
                balanceType="DR" if opening_balance_type == "DEBIT" else "CR",
                narration=f"Opening Balance B/F FY {fy.name}",
                claimId="-",
                employee=ConveyanceExpenseEmployee(name="System", id=""),
                period=fy.start_date.strftime("%b-%y"),
                counterparty="-",
                approvedBy="System",
                attachmentBundleUrl=None,
                costCenter="All",
                customer="-",
                site="-",
                state="-",
                status="Posted",
                rowType="opening",
            )
        )

    for row in rows:
        is_dr = row.entry_type == "DR"

        employee_obj: ConveyanceExpenseEmployee | None = None
        if row.employee_gl_code:
            emp_name = (
                f"{row.first_name} {row.last_name}".strip()
                if row.first_name
                else (row.employee_sl_name or "-")
            )
            employee_obj = ConveyanceExpenseEmployee(
                name=emp_name,
                id=row.employee_code or row.employee_gl_code,
            )

        counterparty = None
        if row.counterparty_gl and row.counterparty_name:
            counterparty = f"{row.counterparty_gl} - {row.counterparty_name}"
        elif row.counterparty_name:
            counterparty = row.counterparty_name

        running = row.running_balance or Decimal("0")

        entries.append(
            ConveyanceExpenseEntry(
                id=str(row.entry_id),
                date=row.date,
                voucherNo=row.voucher_number,
                voucherLink=None,
                entryType="Expense" if is_dr else "Settlement",
                debit=row.amount if is_dr else None,
                credit=None if is_dr else row.amount,
                balance=abs(running),
                balanceType="DR" if running >= 0 else "CR",
                narration=row.narration,
                claimId=row.claim_id or "-",
                employee=employee_obj,
                period=row.date.strftime("%b-%y") if row.date else None,
                counterparty=counterparty or "-",
                approvedBy=str(row.approved_by) if row.approved_by else "-",
                attachmentBundleUrl=row.attachment_url,
                costCenter=row.cost_center or "Unmapped",
                customer=row.customer or "-",
                site=row.site or "-",
                state=row.state or "-",
                status=_conveyance_expense_status(row.journal_status, row.is_reversal),
                rowType="normal",
            )
        )

    return ConveyanceExpenseEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


async def get_conveyance_expense_footer(
    db: AsyncSession,
    *,
    from_date: date | None,
    to_date: date | None,
    cost_center: str | None,
    employee: str | None,
    status_filter: str | None,
) -> ConveyanceExpenseFooterData:
    _validate_date_range(from_date, to_date)
    account = await _resolve_conveyance_expense_account(db)

    EmployeeSL = aliased(SubLedger)

    base_q = (
        select(
            func.coalesce(
                func.sum(case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=Decimal("0"))),
                Decimal("0"),
            ).label("total_debit"),
            func.coalesce(
                func.sum(case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=Decimal("0"))),
                Decimal("0"),
            ).label("total_credit"),
            func.count(case((LedgerEntry.entry_type == "DR", 1))).label("claims_processed"),
            func.count(case((LedgerEntry.entry_type == "CR", 1))).label("reversals"),
        )
        .select_from(LedgerEntry)
        .join(JournalEntry, LedgerEntry.journal_entry_id == JournalEntry.id)
        .outerjoin(EmployeeSL, LedgerEntry.sub_ledger_id == EmployeeSL.id)
        .outerjoin(
            Employee,
            and_(
                EmployeeSL.entity_type == "EMPLOYEE",
                cast(EmployeeSL.entity_id, Integer) == Employee.id,
            ),
        )
        .outerjoin(CostCenter, JournalEntry.cost_center_id == CostCenter.id)
        .where(LedgerEntry.account_id == account.id)
    )

    if from_date:
        base_q = base_q.where(LedgerEntry.date >= from_date)
    if to_date:
        base_q = base_q.where(LedgerEntry.date <= to_date)
    if cost_center:
        base_q = base_q.where(CostCenter.code.ilike(f"%{cost_center.strip()}%"))
    if employee:
        term = f"%{employee.strip()}%"
        base_q = base_q.where(
            or_(
                Employee.employee_code.ilike(term),
                Employee.first_name.ilike(term),
                Employee.last_name.ilike(term),
                EmployeeSL.name.ilike(term),
            )
        )

    status_norm = (status_filter or "all").lower()
    if status_norm == "posted":
        base_q = base_q.where(JournalEntry.status == "POSTED", JournalEntry.is_reversal.is_(False))
    elif status_norm == "reversed":
        base_q = base_q.where(JournalEntry.is_reversal.is_(True))

    row = (await db.execute(base_q)).one()

    total_debit: Decimal = row.total_debit or Decimal("0")
    total_credit: Decimal = row.total_credit or Decimal("0")
    net = total_debit - total_credit
    balance_label = "DR" if net >= 0 else "CR"

    return ConveyanceExpenseFooterData(
        totalDebit=total_debit,
        totalCredit=total_credit,
        netExpenseAmount=net,
        closingBalance=f"₹{abs(net):,.2f} {balance_label}",
        totalClaimsProcessed=int(row.claims_processed or 0),
        totalReversals=int(row.reversals or 0),
    )
