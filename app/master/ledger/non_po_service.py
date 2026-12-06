"""Non-PO ledgers (spec §23): X2003001 Non-PO Expense / L2001003 Non-PO Liability.

erp_accounts' Non-PO module posts each booked claim as one expense voucher (EV-YYYY-NNNNNN):
    Dr X2003001 base expense, Dr A3007001001-003 GST input, Cr L2001003 gross payable.
Payment release (PAY-...) later debits L2001003. The ledger lines are the source of truth for
amounts; the claim tables (schema `accounts`, see non_po_models) supply the descriptive columns.

Source precedence (spec §23.1):
  costCenter  claim's cost centre -> voucher's cost centre
  site        claim snapshot (site_name) -> journal site (account_master.sites)
  siteState   claim snapshot (site_state) -> ledger entry state
  client      claim client (only when billable)
  approvedBy  AM who posted the EV (non_po_expense_vouchers) -> journal approver (accounts.users)
Missing secondary metadata never fails the request: the row is marked dataCompleteness=PARTIAL.

Balances: the running balance is computed over the filtered rows (window function), starting
from the period's opening balance, so it always agrees with the summary for the same filters.
search and entryType only pick rows; they do not change the balances shown.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import and_, case, exists, false, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.journal.models import JournalAttachment, JournalEntry, JournalEntryLine, LedgerEntry
from app.ledger.models import AccountOpeningBalance
from app.master.accounts.models import Account
from app.master.cost_centers.models import CostCenter
from app.master.financial_years.models import FinancialYear
from app.master.ledger.non_po_models import (
    erp_users,
    non_po_attachments,
    non_po_claims,
    non_po_expense_types,
    non_po_vouchers,
)
from app.master.ledger.non_po_schemas import (
    NonPoEntriesData,
    NonPoExpenseEntry,
    NonPoFilterOptions,
    NonPoHeaderDetails,
    NonPoLiabilityEntry,
    NonPoSummaryCards,
    NonPoSummaryData,
)
from app.master.ledger.schemas import PaginationMeta
from app.master.sites.models import Site

ZERO = Decimal("0")
CENT = Decimal("0.01")

OPENING = "Opening"
REVERSAL = "Reversal"
EXPENSE_VOUCHER = "Expense Voucher"
VOUCHER_ACCRUED = "Voucher Accrued"
PAYMENT = "Payment"

_ROLE_ABBR = {"ACCOUNT_MANAGER": "AM", "ACCOUNT_EXECUTIVE": "AE"}


@dataclass(frozen=True)
class NonPoLedger:
    """What differs between the two Non-PO ledgers."""
    name: str
    nature: str                 # EXPENSE | LIABILITY (normal side DR | CR)
    folder: str                 # rejected with INVALID_GL_CODE
    code_pattern: re.Pattern
    expected: str               # for error messages
    account_type: str
    description: str
    entry_types: tuple[str, ...]

    @property
    def normal_side(self) -> str:
        return "DR" if self.nature == "EXPENSE" else "CR"

    def entry_type(self, side: str, is_reversal: bool) -> str:
        """Label of a posting. Expense: DR = the booked voucher; a CR (reversal or adjustment) is a
        Reversal. Liability: CR = voucher accrued, DR = payment, reversal journals are Reversal."""
        if self.nature == "EXPENSE":
            return EXPENSE_VOUCHER if side == "DR" and not is_reversal else REVERSAL
        if is_reversal:
            return REVERSAL
        return VOUCHER_ACCRUED if side == "CR" else PAYMENT

    def entry_type_condition(self, label: str, side_col, reversal_col):
        """SQL predicate selecting the rows entry_type() labels `label` (Opening matches no posting)."""
        not_reversal = reversal_col.is_(False)
        if label == OPENING:
            return false()
        if self.nature == "EXPENSE":
            if label == EXPENSE_VOUCHER:
                return and_(side_col == "DR", not_reversal)
            return or_(side_col == "CR", reversal_col.is_(True))
        if label == REVERSAL:
            return reversal_col.is_(True)
        return and_(side_col == ("CR" if label == VOUCHER_ACCRUED else "DR"), not_reversal)


EXPENSE_LEDGER = NonPoLedger(
    name="Non-PO Expense",
    nature="EXPENSE",
    folder="X2003",
    code_pattern=re.compile(r"^X2003\d{3}$"),
    expected="a postable Non-PO Expense ledger X2003XXX, e.g. X2003001",
    account_type="Expense (P&L)",
    description="Emergency & Unplanned Non-PO Operational Expense Ledger",
    entry_types=(OPENING, EXPENSE_VOUCHER, REVERSAL),
)

LIABILITY_LEDGER = NonPoLedger(
    name="Non-PO Liability",
    nature="LIABILITY",
    folder="L2001",
    code_pattern=re.compile(r"^L2001003$"),
    expected="the Non-PO Liability ledger L2001003",
    account_type="Current Liability",
    description="Shared Liability Ledger for Approved Non-PO Emergency Expense Payables",
    entry_types=(OPENING, VOUCHER_ACCRUED, PAYMENT, REVERSAL),
)


@dataclass(frozen=True)
class Filters:
    from_date: date | None = None
    to_date: date | None = None
    cost_center: str | None = None
    site_state: str | None = None
    billable: str | None = None          # "Yes" | "No"
    include_reversed: bool = False

    @property
    def has_dimension(self) -> bool:
        return bool(self.cost_center or self.site_state or self.billable)


@dataclass(frozen=True)
class Period:
    fy: FinancialYear | None
    start: date | None                    # first day shown; opening balance is as of this day
    end: date | None


# ---- pure helpers ---------------------------------------------------------------------------

def _q(value) -> Decimal:
    return Decimal(value or 0).quantize(CENT)


def _clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def split_balance(ledger: NonPoLedger, signed: Decimal) -> tuple[Decimal, str]:
    """Signed balance on the ledger's normal side -> (absolute amount, DR|CR)."""
    other = "CR" if ledger.normal_side == "DR" else "DR"
    return _q(abs(signed)), ledger.normal_side if signed >= 0 else other


def fy_label(fy: FinancialYear) -> str:
    """'FY 2026-27' from the year's dates (stored names vary: FY2026-27, 2026-27, ...)."""
    return f"FY {fy.start_date.year}-{str(fy.end_date.year)[-2:]}"


def period_label(start: date | None, end: date | None) -> str | None:
    if start and end:
        return f"{start:%b %Y} - {end:%b %Y}"
    return None


def approved_by_label(voucher_posted_by: str | None, user_name: str | None, user_role: str | None,
                      approver_id) -> str | None:
    """'Deepak Sharma (AM)': the AM who posted the EV, else the journal's approver."""
    if voucher_posted_by:
        return f"{voucher_posted_by} (AM)"
    if user_name:
        role = _ROLE_ABBR.get(user_role or "", (user_role or "").replace("_", " ").title())
        return f"{user_name} ({role})" if role else user_name
    return str(approver_id) if approver_id else None


def data_completeness(ledger: NonPoLedger, row) -> str:
    required = [row.claim_no, row.cost_center, row.site, row.site_state, row.billable, row.beneficiary]
    if ledger.nature == "EXPENSE":
        required.append(row.expense_type)
    return "FULL" if all(v is not None and v != "" for v in required) else "PARTIAL"


def validate_gl_format(ledger: NonPoLedger, gl_code: str) -> str:
    code = (gl_code or "").strip().upper()
    if code == ledger.folder:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_GL_CODE",
                    "message": f"'{code}' is a folder account (isPostable=false). Expected {ledger.expected}.",
                    "glCode": gl_code},
        )
    if not ledger.code_pattern.match(code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_GL_CODE", "message": f"'{gl_code}' is not {ledger.expected}.",
                    "glCode": gl_code},
        )
    return code


def _validate_dates(from_date: date | None, to_date: date | None) -> None:
    if from_date and to_date and from_date > to_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_DATE_RANGE",
                    "message": f"fromDate ({from_date}) must not be after toDate ({to_date}).",
                    "fromDate": str(from_date), "toDate": str(to_date)},
        )


def page_window(total: int, page: int, limit: int, opening_first: bool | None) -> tuple[int, int, bool]:
    """Pagination over the postings plus an optional opening row, which sits before the first
    posting (ascending) or after the last (descending). Returns (db offset, db limit, show opening
    on this page). opening_first None = no opening row."""
    start = (page - 1) * limit
    if opening_first is None:
        return start, limit, False
    if opening_first:
        if start == 0:
            return 0, max(limit - 1, 0), True
        return start - 1, limit, False
    shows = start <= total < start + limit
    return start, limit, shows


# ---- lookups ----------------------------------------------------------------------------------

async def _resolve_account(db: AsyncSession, ledger: NonPoLedger, gl_code: str) -> tuple[Account, str | None]:
    code = validate_gl_format(ledger, gl_code)
    Parent = aliased(Account)
    row = (await db.execute(
        select(Account, Parent.gl_code).outerjoin(Parent, Parent.id == Account.parent_id)
        .where(Account.gl_code == code)
    )).one_or_none()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "GL_NOT_FOUND", "message": f"GL account '{code}' does not exist.", "glCode": gl_code},
        )
    account, parent_code = row
    if not account.is_leaf or account.nature != ledger.nature:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_GL_CODE",
                    "message": (f"'{code}' is not postable as a {ledger.name} ledger "
                                f"(isPostable={account.is_leaf}, nature={account.nature})."),
                    "glCode": gl_code},
        )
    return account, parent_code


async def _period(db: AsyncSession, filters: Filters) -> Period:
    """The financial year holding the requested period (fromDate, else toDate, else today), not the
    'active' flag: the ledger is read by period. Dates left out default to that year's bounds."""
    anchor = filters.from_date or filters.to_date or date.today()
    fy = (await db.execute(
        select(FinancialYear).where(FinancialYear.start_date <= anchor, FinancialYear.end_date >= anchor)
        .order_by(FinancialYear.start_date.desc()).limit(1)
    )).scalar_one_or_none()
    if fy is None:
        return Period(None, filters.from_date, filters.to_date)
    return Period(fy, filters.from_date or fy.start_date, filters.to_date or fy.end_date)


async def _fy_opening(db: AsyncSession, ledger: NonPoLedger, account: Account, fy: FinancialYear | None) -> Decimal:
    """Account-level opening balance of the year, signed toward the ledger's normal side."""
    if fy is None:
        return ZERO
    ob = (await db.execute(
        select(AccountOpeningBalance).where(
            AccountOpeningBalance.account_id == account.id,
            AccountOpeningBalance.sub_ledger_id.is_(None),
            AccountOpeningBalance.financial_year_id == fy.id,
        )
    )).scalar_one_or_none()
    if ob is None:
        return ZERO
    normal = "DEBIT" if ledger.nature == "EXPENSE" else "CREDIT"
    return ob.opening_balance if ob.balance_type == normal else -ob.opening_balance


# ---- query building ---------------------------------------------------------------------------

def _signed(ledger: NonPoLedger):
    """Ledger amount toward the normal side: + increases the balance, - decreases it."""
    return case((LedgerEntry.entry_type == ledger.normal_side, LedgerEntry.amount), else_=-LedgerEntry.amount)


def _postings(ledger: NonPoLedger, account: Account, filters: Filters,
              date_from: date | None, date_to: date | None, *, dimensions: bool = True):
    """One row per posting on the account with every display column resolved by the source
    precedence. Filters on dates, reversals and (optionally) costCenter / siteState / billable."""
    Claim, Voucher, ExpType, User = non_po_claims, non_po_vouchers, non_po_expense_types, erp_users
    ClaimCC = aliased(CostCenter)
    JournalCC = aliased(CostCenter)
    Reversal = aliased(JournalEntry)

    cost_center = func.coalesce(ClaimCC.code, JournalCC.code)
    site = func.coalesce(Claim.c.site_name, Site.name)
    site_state = func.coalesce(Claim.c.site_state, LedgerEntry.state)
    claim_attachments = (
        select(func.count(non_po_attachments.c.id))
        .where(non_po_attachments.c.claim_id == Claim.c.id, non_po_attachments.c.is_deleted.is_(False))
        .scalar_subquery()
    )
    journal_attachments = (
        select(func.count(JournalAttachment.id))
        .where(JournalAttachment.journal_entry_id == LedgerEntry.journal_entry_id)
        .correlate(LedgerEntry)
        .scalar_subquery()
    )

    q = (
        select(
            LedgerEntry.id.label("entry_id"),
            LedgerEntry.date.label("date"),
            LedgerEntry.entry_type.label("side"),
            LedgerEntry.amount.label("amount"),
            _signed(ledger).label("signed"),
            JournalEntry.voucher_number.label("voucher_no"),
            JournalEntry.status.label("entry_status"),
            func.coalesce(JournalEntry.is_reversal, False).label("is_reversal"),
            func.coalesce(JournalEntryLine.narration, JournalEntry.narration).label("narration"),
            JournalEntry.approved_by.label("approver_id"),
            Claim.c.claim_no.label("claim_no"),
            cost_center.label("cost_center"),
            site.label("site"),
            site_state.label("site_state"),
            ExpType.c.name.label("expense_type"),
            Claim.c.billable.label("billable"),
            Claim.c.client_id.label("client_id"),
            Claim.c.client_name.label("client_name"),
            Claim.c.account_holder_name.label("beneficiary"),
            Voucher.c.posted_by_name.label("voucher_posted_by"),
            User.c.full_name.label("user_name"),
            User.c.role.label("user_role"),
            (func.coalesce(claim_attachments, 0) + func.coalesce(journal_attachments, 0)).label("attachments"),
        )
        .select_from(LedgerEntry)
        .join(JournalEntry, JournalEntry.id == LedgerEntry.journal_entry_id)
        .join(JournalEntryLine, JournalEntryLine.id == LedgerEntry.journal_line_id)
        .outerjoin(Claim, and_(Claim.c.claim_no == JournalEntry.source_ref_no, Claim.c.is_deleted.is_(False)))
        .outerjoin(ExpType, ExpType.c.id == Claim.c.expense_type_id)
        .outerjoin(Voucher, and_(Voucher.c.journal_entry_id == JournalEntry.id, Voucher.c.is_deleted.is_(False)))
        .outerjoin(User, User.c.id == JournalEntry.approved_by)
        .outerjoin(ClaimCC, ClaimCC.id == Claim.c.cost_center_id)
        .outerjoin(JournalCC, JournalCC.id == JournalEntry.cost_center_id)
        .outerjoin(Site, Site.id == JournalEntry.site_id)
        .where(LedgerEntry.account_id == account.id)
    )
    if date_from:
        q = q.where(LedgerEntry.date >= date_from)
    if date_to:
        q = q.where(LedgerEntry.date <= date_to)
    if not filters.include_reversed:
        # Hide reversal journals and the journals they reversed; each pair nets to zero.
        q = q.where(
            func.coalesce(JournalEntry.is_reversal, False).is_(False),
            ~exists().where(Reversal.reversed_entry_id == JournalEntry.id),
        )
    if dimensions:
        if filters.cost_center:
            q = q.where(func.upper(cost_center) == filters.cost_center.strip().upper())
        if filters.site_state:
            q = q.where(func.lower(site_state) == filters.site_state.strip().lower())
        if filters.billable:
            q = q.where(Claim.c.billable.is_(filters.billable == "Yes"))
    return q


async def _opening_balance(db: AsyncSession, ledger: NonPoLedger, account: Account, filters: Filters,
                           period: Period) -> Decimal:
    """Balance before period.start: the year's account opening balance (left out when costCenter /
    siteState / billable is set, since it cannot be split that way) plus the filtered postings from
    the start of the year up to the day before period.start."""
    if period.start is None:
        return ZERO
    base = ZERO if filters.has_dimension else await _fy_opening(db, ledger, account, period.fy)
    since = period.fy.start_date if period.fy else None
    if since is not None and since >= period.start:
        return base
    earlier = _postings(ledger, account, filters, since, None).where(LedgerEntry.date < period.start).subquery()
    moved = await db.scalar(select(func.coalesce(func.sum(earlier.c.signed), ZERO)))
    return base + Decimal(moved or 0)


# ---- endpoints ----------------------------------------------------------------------------------

async def get_summary(db: AsyncSession, ledger: NonPoLedger, *, gl_code: str, filters: Filters) -> NonPoSummaryData:
    _validate_dates(filters.from_date, filters.to_date)
    account, parent_code = await _resolve_account(db, ledger, gl_code)
    period = await _period(db, filters)
    opening = await _opening_balance(db, ledger, account, filters, period)

    rows = _postings(ledger, account, filters, period.start, period.end).subquery()
    totals = (await db.execute(
        select(
            func.coalesce(func.sum(case((rows.c.side == "DR", rows.c.amount), else_=ZERO)), ZERO).label("dr"),
            func.coalesce(func.sum(case((rows.c.side == "CR", rows.c.amount), else_=ZERO)), ZERO).label("cr"),
            func.count().label("n"),
            func.count(func.distinct(rows.c.site)).label("sites"),
        )
    )).one()

    # Options span the whole period, ignoring the dimension filters, so the dropdowns stay stable.
    all_rows = _postings(ledger, account, filters, period.start, period.end, dimensions=False).subquery()
    cost_centers = (await db.execute(
        select(all_rows.c.cost_center).where(all_rows.c.cost_center.is_not(None)).distinct().order_by(all_rows.c.cost_center)
    )).scalars().all()
    site_states = (await db.execute(
        select(all_rows.c.site_state).where(all_rows.c.site_state.is_not(None)).distinct().order_by(all_rows.c.site_state)
    )).scalars().all()

    dr, cr = _q(totals.dr), _q(totals.cr)
    movement = dr - cr if ledger.normal_side == "DR" else cr - dr
    closing, balance_type = split_balance(ledger, opening + movement)
    return NonPoSummaryData(
        generatedAt=datetime.now(timezone.utc),
        currency="INR",
        headerDetails=NonPoHeaderDetails(
            glCode=account.gl_code,
            parentGl=parent_code,
            accountName=account.name,
            accountType=ledger.account_type,
            financialYear=fy_label(period.fy) if period.fy else None,
            period=period_label(period.start, period.end),
            openingBalanceDate=period.start,
            status="Active" if account.is_active else "Inactive",
            description=ledger.description,
            totalSites=int(totals.sites or 0),
            totalTransactions=int(totals.n or 0),
        ),
        summaryCards=NonPoSummaryCards(
            openingBalance=_q(opening),
            totalDebit=dr,
            totalCredit=cr,
            closingBalance=closing,
            balanceType=balance_type,
        ),
        filterOptions=NonPoFilterOptions(costCenters=list(cost_centers), siteStates=list(site_states)),
    )


_SORT = {"date": "date", "debit": "debit", "voucherNo": "voucher_no"}


async def get_entries(
    db: AsyncSession, ledger: NonPoLedger, *, gl_code: str, filters: Filters, page: int, limit: int,
    entry_type: str | None, search: str | None, sort_by: str, sort_order: str,
) -> NonPoEntriesData:
    _validate_dates(filters.from_date, filters.to_date)
    if entry_type is not None and entry_type not in ledger.entry_types:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_ENTRY_TYPE",
                    "message": f"entryType must be one of: {', '.join(ledger.entry_types)}.", "entryType": entry_type},
        )
    account, _ = await _resolve_account(db, ledger, gl_code)
    period = await _period(db, filters)
    opening = await _opening_balance(db, ledger, account, filters, period)

    base = _postings(ledger, account, filters, period.start, period.end)
    base = base.add_columns(
        func.sum(_signed(ledger)).over(order_by=(LedgerEntry.date, LedgerEntry.id)).label("running"),
        case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=ZERO).label("debit"),
    )
    rows = base.subquery()

    q = select(rows)
    if entry_type:
        q = q.where(ledger.entry_type_condition(entry_type, rows.c.side, rows.c.is_reversal))
    search = _clean(search)
    if search:
        like = f"%{search}%"
        q = q.where(or_(*(rows.c[col].ilike(like) for col in
                          ("voucher_no", "claim_no", "site", "client_name", "beneficiary", "narration"))))

    total = await db.scalar(select(func.count()).select_from(q.subquery())) or 0

    descending = sort_order == "desc"
    sort_col = rows.c[_SORT.get(sort_by, "date")]
    order = [sort_col.desc() if descending else sort_col.asc()]
    if sort_by != "date":
        order.append(rows.c.date.desc() if descending else rows.c.date.asc())
    order.append(rows.c.entry_id.desc() if descending else rows.c.entry_id.asc())

    # The opening row belongs to the chronological view of all postings only.
    has_opening = period.start is not None and sort_by == "date" and not search and entry_type in (None, OPENING)
    opening_first = (not descending) if has_opening else None
    offset, db_limit, show_opening = page_window(total, page, limit, opening_first)

    result = (await db.execute(q.order_by(*order).offset(offset).limit(db_limit))).all() if db_limit else []

    entry_cls = NonPoExpenseEntry if ledger.nature == "EXPENSE" else NonPoLiabilityEntry
    entries = [_entry(ledger, entry_cls, r, opening) for r in result]
    if show_opening:
        row = _opening_entry(ledger, entry_cls, account, period.start, opening)
        entries = [row, *entries] if opening_first else [*entries, row]

    return NonPoEntriesData(
        entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total + (1 if has_opening else 0)),
    )


def _entry(ledger: NonPoLedger, entry_cls, r, opening: Decimal):
    balance, balance_type = split_balance(ledger, opening + Decimal(r.running or 0))
    billable = None if r.billable is None else ("Yes" if r.billable else "No")
    fields = dict(
        entryId=str(r.entry_id),
        date=r.date,
        voucherNo=r.voucher_no,
        voucherLink=None,
        claimId=r.claim_no,
        entryType=ledger.entry_type(r.side, bool(r.is_reversal)),
        rowType="normal",
        costCenter=r.cost_center,
        site=r.site,
        siteState=r.site_state,
        billable=billable,
        clientId=r.client_id if r.billable else None,
        clientName=r.client_name if r.billable else None,
        beneficiary=r.beneficiary,
        debit=_q(r.amount) if r.side == "DR" else _q(0),
        credit=_q(r.amount) if r.side == "CR" else _q(0),
        balance=balance,
        balanceType=balance_type,
        narration=r.narration,
        approvedBy=approved_by_label(r.voucher_posted_by, r.user_name, r.user_role, r.approver_id),
        entryStatus=r.entry_status,
        attachments=int(r.attachments or 0),
        dataCompleteness=data_completeness(ledger, r),
    )
    if entry_cls is NonPoExpenseEntry:
        fields["expenseType"] = r.expense_type
    return entry_cls(**fields)


def _opening_entry(ledger: NonPoLedger, entry_cls, account: Account, on: date, opening: Decimal):
    balance, balance_type = split_balance(ledger, opening)
    return entry_cls(
        entryId=f"opening-{account.gl_code}-{on.isoformat()}",
        date=on,
        voucherNo="Opening Balance",
        voucherLink=None,
        claimId=None,
        entryType=OPENING,
        rowType="opening",
        debit=_q(0),
        credit=_q(0),
        balance=balance,
        balanceType=balance_type,
        narration=f"Opening balance b/f as on {on:%d-%b-%Y}",
        approvedBy=None,
        entryStatus="POSTED",
        attachments=0,
        dataCompleteness="FULL",
    )
