"""Branch-wise salary ledgers (X1001{bbb}{nnn} expense / L2002{bbb}{nnn} liability, bbb >= 101).

These are posted by erp_accounts' payroll branch salary lock JV: one JV per branch per month,
each salary head as a debit/credit pair of consecutive journal lines. The single-account salary
endpoints (/expense/salary-wages = X2001001001, /salary-liability = L2002001..009) do not cover
them; these endpoints do.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.journal.models import JournalEntry, JournalEntryLine, LedgerEntry
from app.ledger.models import AccountOpeningBalance
from app.master.accounts.models import Account
from app.master.cost_centers.models import CostCenter
from app.master.financial_years.models import FinancialYear
from app.master.ledger.branch_salary_schemas import (
    BranchSalaryBranch,
    BranchSalaryBranchEntriesData,
    BranchSalaryBranchEntry,
    BranchSalaryBranchFooterData,
    BranchSalaryBranchHeaderData,
    BranchSalaryEntriesData,
    BranchSalaryEntry,
    BranchSalaryFooterData,
    BranchSalaryHeadTotal,
    BranchSalaryHeaderData,
    BranchSalaryLedgerItem,
    BranchSalaryLedgersData,
    BranchSalaryTotals,
)
from app.master.ledger.schemas import PaginationMeta

EXPENSE_ROOT, LIABILITY_ROOT = "X1001", "L2002"
_GL = re.compile(r"^(?P<root>X1001|L2002)(?P<branch>[1-9][0-9]{2})(?P<head>[0-9]{3})$")
_BRANCH_NO = re.compile(r"^[1-9][0-9]{2}$")
ZERO = Decimal("0")
CENT = Decimal("0.01")


def _q(value) -> Decimal:
    """Money to exactly two decimals, so zero reads "0.00" like every other amount."""
    return Decimal(value or 0).quantize(CENT)
_VOUCHER_TYPE_LABEL = {"JOURNAL_VOUCHER": "Journal Voucher", "PAYMENT_VOUCHER": "Payment Voucher"}


# ---- pure helpers ---------------------------------------------------------------------------

def parse_branch_salary_gl(gl_code: str) -> tuple[str, str, str]:
    """'X1001120001' -> ('X1001', '120', '001'). 422 for anything that is not a branch salary leaf code."""
    m = _GL.match(gl_code or "")
    if not m:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "GL_INVALID_RANGE",
                "message": (
                    f"'{gl_code}' is not a branch salary ledger. Expected X1001{{bbb}}{{nnn}} (expense) or "
                    "L2002{bbb}{nnn} (liability), with branch number bbb from 101, e.g. X1001120001."
                ),
                "glCode": gl_code,
            },
        )
    return m["root"], m["branch"], m["head"]


def validate_branch_no(branch_no: str) -> str:
    if not _BRANCH_NO.match(branch_no or ""):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "BRANCH_INVALID", "message": f"'{branch_no}' is not a branch number (101..999).",
                    "branchNo": branch_no},
        )
    return branch_no


def signed_balance(nature: str, debit: Decimal, credit: Decimal) -> Decimal:
    """Balance on the account's normal side: expense = DR - CR, liability = CR - DR."""
    return debit - credit if nature == "EXPENSE" else credit - debit


def format_balance(nature: str, balance: Decimal) -> str:
    normal, other = ("DR", "CR") if nature == "EXPENSE" else ("CR", "DR")
    return f"{abs(balance):,.2f} {normal if balance >= 0 else other}"


def head_name(ledger_name: str, branch_name: str) -> str:
    """'MUMBAI - Basic Salary Expense' -> 'Basic Salary'; 'MUMBAI - Employer PF Payable' -> 'Employer PF';
    'MUMBAI - Salary Deduction Clearing' stays 'Salary Deduction Clearing'."""
    name = ledger_name
    prefix = f"{branch_name} - "
    if name.upper().startswith(prefix.upper()):
        name = name[len(prefix):]
    for suffix in (" Expense", " Liability", " Payable"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


def build_head_totals(
    expense: list[BranchSalaryLedgerItem], liability: list[BranchSalaryLedgerItem], branch_name: str,
) -> tuple[list[BranchSalaryHeadTotal], BranchSalaryTotals]:
    """Pair each head's expense and liability ledger (same head number) and total the branch.
    Only heads with postings are listed; the name comes from the side that was posted to
    (expense first), so e.g. head 012 reads 'PF Employee Payable', not its unused expense ledger."""
    exp = {i.headNo: i for i in expense}
    liab = {i.headNo: i for i in liability}
    heads: list[BranchSalaryHeadTotal] = []
    for no in sorted(exp.keys() | liab.keys()):
        e, l = exp.get(no), liab.get(no)
        tx = (e.transactions if e else 0) + (l.transactions if l else 0)
        if not tx:
            continue
        named_by = e if e and e.transactions else l
        heads.append(BranchSalaryHeadTotal(
            headNo=no,
            headName=head_name(named_by.name, branch_name),
            expenseGl=e.glCode if e else None,
            expenseAmount=_q(signed_balance("EXPENSE", e.totalDebit, e.totalCredit) if e else ZERO),
            liabilityGl=l.glCode if l else None,
            liabilityAmount=_q(signed_balance("LIABILITY", l.totalDebit, l.totalCredit) if l else ZERO),
            transactions=tx,
        ))
    everything = expense + liability
    total_debit = sum((i.totalDebit for i in everything), ZERO)
    total_credit = sum((i.totalCredit for i in everything), ZERO)
    totals = BranchSalaryTotals(
        totalExpense=_q(sum((h.expenseAmount for h in heads), ZERO)),
        totalLiability=_q(sum((h.liabilityAmount for h in heads), ZERO)),
        totalDebit=_q(total_debit),
        totalCredit=_q(total_credit),
        isBalanced=total_debit == total_credit,
        headsWithPostings=len(heads),
        transactions=sum(i.transactions for i in everything),
    )
    return heads, totals


def _validate_dates(from_date: date | None, to_date: date | None) -> None:
    if from_date and to_date and from_date > to_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "INVALID_DATE_RANGE", "message": "fromDate must be on or before toDate."},
        )


# ---- lookups ----------------------------------------------------------------------------------

async def _branch_folders(db: AsyncSession, branch_no: str) -> tuple[Account, Account]:
    rows = (await db.execute(
        select(Account).where(Account.gl_code.in_([f"{EXPENSE_ROOT}{branch_no}", f"{LIABILITY_ROOT}{branch_no}"]))
    )).scalars().all()
    by_code = {a.gl_code: a for a in rows}
    exp, liab = by_code.get(f"{EXPENSE_ROOT}{branch_no}"), by_code.get(f"{LIABILITY_ROOT}{branch_no}")
    if exp is None or liab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "BRANCH_NOT_FOUND",
                    "message": f"No salary ledger folders X1001{branch_no} / L2002{branch_no}.",
                    "branchNo": branch_no},
        )
    return exp, liab


async def _resolve_account(db: AsyncSession, gl_code: str) -> tuple[Account, Account, str, str]:
    """-> (account, branch folder, branch_no, head_no); the account must be an active-or-not leaf
    directly under its branch folder."""
    root, branch_no, head_no = parse_branch_salary_gl(gl_code)
    account = (await db.execute(select(Account).where(Account.gl_code == gl_code))).scalar_one_or_none()
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "GL_NOT_FOUND", "message": f"GL account '{gl_code}' does not exist.", "glCode": gl_code},
        )
    folder = (await db.execute(select(Account).where(Account.id == account.parent_id))).scalar_one_or_none()
    if not account.is_leaf or folder is None or folder.gl_code != f"{root}{branch_no}":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "GL_NOT_POSTABLE",
                    "message": f"'{gl_code}' is not a postable ledger under branch folder {root}{branch_no}.",
                    "glCode": gl_code},
        )
    return account, folder, branch_no, head_no


def _date_filters(from_date: date | None, to_date: date | None) -> list:
    conds = []
    if from_date:
        conds.append(LedgerEntry.date >= from_date)
    if to_date:
        conds.append(LedgerEntry.date <= to_date)
    return conds


def _sum_dr_cr():
    return (
        func.coalesce(func.sum(case((LedgerEntry.entry_type == "DR", LedgerEntry.amount), else_=ZERO)), ZERO),
        func.coalesce(func.sum(case((LedgerEntry.entry_type == "CR", LedgerEntry.amount), else_=ZERO)), ZERO),
    )


# ---- endpoints ----------------------------------------------------------------------------------

async def list_branches(db: AsyncSession) -> list[BranchSalaryBranch]:
    """Every branch that has both an expense (X1001bbb) and a liability (L2002bbb) salary folder."""
    folders = (await db.execute(
        select(Account.gl_code, Account.name).where(
            or_(Account.gl_code.op("~")(r"^X1001[1-9][0-9]{2}$"), Account.gl_code.op("~")(r"^L2002[1-9][0-9]{2}$")),
            Account.is_leaf.is_(False),
        )
    )).all()
    exp = {code[5:]: name for code, name in folders if code.startswith(EXPENSE_ROOT)}
    liab = {code[5:]: name for code, name in folders if code.startswith(LIABILITY_ROOT)}
    return [
        BranchSalaryBranch(branchNo=no, branchName=exp[no], expenseFolder=f"{EXPENSE_ROOT}{no}",
                           liabilityFolder=f"{LIABILITY_ROOT}{no}")
        for no in sorted(exp.keys() & liab.keys())
    ]


async def get_branch_ledgers(
    db: AsyncSession, *, branch_no: str, from_date: date | None, to_date: date | None,
) -> BranchSalaryLedgersData:
    """All salary ledgers of one branch with their totals (one grouped query, no N+1)."""
    validate_branch_no(branch_no)
    _validate_dates(from_date, to_date)
    exp_folder, liab_folder = await _branch_folders(db, branch_no)

    debit, credit = _sum_dr_cr()
    totals = (
        select(LedgerEntry.account_id, debit.label("dr"), credit.label("cr"), func.count(LedgerEntry.id).label("n"))
        .where(*_date_filters(from_date, to_date))
        .group_by(LedgerEntry.account_id)
        .subquery()
    )
    rows = (await db.execute(
        select(Account, totals.c.dr, totals.c.cr, totals.c.n)
        .outerjoin(totals, totals.c.account_id == Account.id)
        .where(Account.parent_id.in_([exp_folder.id, liab_folder.id]), Account.is_leaf.is_(True))
        .order_by(Account.gl_code)
    )).all()

    expense, liability = [], []
    for acct, dr, cr, n in rows:
        dr, cr = _q(dr), _q(cr)
        item = BranchSalaryLedgerItem(
            glCode=acct.gl_code, name=acct.name, headNo=acct.gl_code[-3:], nature=acct.nature,
            totalDebit=dr, totalCredit=cr,
            closingBalance=format_balance(acct.nature, signed_balance(acct.nature, dr, cr)),
            transactions=int(n or 0),
        )
        (expense if acct.parent_id == exp_folder.id else liability).append(item)
    heads, totals = build_head_totals(expense, liability, exp_folder.name)
    return BranchSalaryLedgersData(
        branchNo=branch_no, branchName=exp_folder.name, fromDate=from_date, toDate=to_date,
        totalHeads=len({i.headNo for i in expense + liability}),
        totalLedgers=len(expense) + len(liability),
        expenseLedgerCount=len(expense), liabilityLedgerCount=len(liability),
        heads=heads, totals=totals, expenseLedgers=expense, liabilityLedgers=liability,
    )


async def get_header(db: AsyncSession, *, gl_code: str) -> BranchSalaryHeaderData:
    account, folder, branch_no, head_no = await _resolve_account(db, gl_code)
    fy = (await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))).scalar_one_or_none()
    opening = None
    if fy:
        ob = (await db.execute(
            select(AccountOpeningBalance).where(
                AccountOpeningBalance.account_id == account.id,
                AccountOpeningBalance.sub_ledger_id.is_(None),
                AccountOpeningBalance.financial_year_id == fy.id,
            )
        )).scalar_one_or_none()
        opening = ob.opening_balance if ob else None
    return BranchSalaryHeaderData(
        accountCode=account.gl_code, accountName=account.name, branchNo=branch_no, branchName=folder.name,
        headNo=head_no, accountType="Expense Account" if account.nature == "EXPENSE" else "Liability Account",
        nature=account.nature, financialYear=fy.name if fy else "N/A", openingBalance=opening,
    )


def _entries_query(account_filter, from_date: date | None, to_date: date | None, search: str | None):
    """Postings joined to their voucher, cost center and counterparty. Salary lock JVs post each head
    as DR then CR on consecutive lines, so a line's counterparty is its pair; other vouchers fall
    back to the ledger entry's stored counterparty account."""
    PairLine = aliased(JournalEntryLine)
    PairAccount = aliased(Account)
    StoredCounterparty = aliased(Account)
    Posted = aliased(Account)
    pair_id = case((LedgerEntry.entry_type == "DR", LedgerEntry.journal_line_id + 1),
                   else_=LedgerEntry.journal_line_id - 1)
    q = (
        select(
            LedgerEntry.id, LedgerEntry.entry_type, LedgerEntry.amount, LedgerEntry.running_balance, LedgerEntry.date,
            JournalEntry.voucher_number, JournalEntry.voucher_type, JournalEntry.status, JournalEntry.narration,
            JournalEntry.source_module, JournalEntry.source_ref_no,
            CostCenter.code.label("cc_code"), CostCenter.name.label("cc_name"),
            func.coalesce(PairAccount.gl_code, StoredCounterparty.gl_code).label("cp_gl"),
            func.coalesce(PairAccount.name, StoredCounterparty.name).label("cp_name"),
            JournalEntryLine.narration.label("line_narration"),
            Posted.gl_code.label("gl_code"), Posted.name.label("ledger_name"), Posted.nature.label("nature"),
        )
        .join(JournalEntry, JournalEntry.id == LedgerEntry.journal_entry_id)
        .join(JournalEntryLine, JournalEntryLine.id == LedgerEntry.journal_line_id)
        .join(Posted, Posted.id == LedgerEntry.account_id)
        .outerjoin(CostCenter, CostCenter.id == JournalEntry.cost_center_id)
        .outerjoin(PairLine, (PairLine.id == pair_id)
                   & (PairLine.journal_entry_id == LedgerEntry.journal_entry_id)
                   & (PairLine.entry_type != LedgerEntry.entry_type)
                   & (PairLine.amount == LedgerEntry.amount))
        .outerjoin(PairAccount, PairAccount.id == PairLine.account_id)
        .outerjoin(StoredCounterparty, StoredCounterparty.id == LedgerEntry.counterparty_account_id)
        .where(account_filter, *_date_filters(from_date, to_date))
    )
    if search:
        like = f"%{search.strip()}%"
        q = q.where(or_(JournalEntry.voucher_number.ilike(like), JournalEntry.narration.ilike(like),
                        JournalEntryLine.narration.ilike(like), JournalEntry.source_ref_no.ilike(like)))
    return q, Posted


async def get_entries(
    db: AsyncSession, *, gl_code: str, page: int, limit: int,
    from_date: date | None, to_date: date | None, search: str | None,
) -> BranchSalaryEntriesData:
    _validate_dates(from_date, to_date)
    account, _, _, _ = await _resolve_account(db, gl_code)
    q, _ = _entries_query(LedgerEntry.account_id == account.id, from_date, to_date, search)

    total = await db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = (await db.execute(
        q.order_by(LedgerEntry.date.asc(), LedgerEntry.id.asc()).offset((page - 1) * limit).limit(limit)
    )).all()

    entries = []
    for i, r in enumerate(rows, start=(page - 1) * limit + 1):
        is_dr = r.entry_type == "DR"
        entries.append(BranchSalaryEntry(
            srNo=i, date=r.date,
            voucherType=_VOUCHER_TYPE_LABEL.get(r.voucher_type, r.voucher_type),
            voucherNo=r.voucher_number, status=r.status,
            sourceModule=r.source_module, sourceRef=r.source_ref_no,
            costCenter=f"{r.cc_name} ({r.cc_code})" if r.cc_code else None,
            counterpartyLedger=f"{r.cp_name} ({r.cp_gl})" if r.cp_gl else None,
            narration=r.line_narration or r.narration,
            debit=r.amount if is_dr else None, credit=None if is_dr else r.amount,
            balanceFormatted=format_balance(account.nature, Decimal(r.running_balance or 0)),
        ))
    return BranchSalaryEntriesData(entries=entries, pagination=PaginationMeta.build(page=page, limit=limit, total=total))


async def get_footer(
    db: AsyncSession, *, gl_code: str, from_date: date | None, to_date: date | None,
) -> BranchSalaryFooterData:
    _validate_dates(from_date, to_date)
    account, _, _, _ = await _resolve_account(db, gl_code)
    debit, credit = _sum_dr_cr()
    row = (await db.execute(
        select(debit.label("dr"), credit.label("cr"), func.count(LedgerEntry.id).label("n"))
        .where(LedgerEntry.account_id == account.id, *_date_filters(from_date, to_date))
    )).one()
    dr, cr = _q(row.dr), _q(row.cr)
    return BranchSalaryFooterData(
        totalDebit=dr, totalCredit=cr,
        closingBalance=format_balance(account.nature, signed_balance(account.nature, dr, cr)),
        totalTransactions=int(row.n or 0),
    )


# ---- by branch (all salary ledgers of one branch) -----------------------------------------------

_HEAD_NO = re.compile(r"^[0-9]{3}$")


async def _branch_leaf_ids(db: AsyncSession, exp_folder: Account, liab_folder: Account) -> list[int]:
    return list((await db.execute(
        select(Account.id).where(Account.parent_id.in_([exp_folder.id, liab_folder.id]), Account.is_leaf.is_(True))
    )).scalars().all())


async def get_branch_header(db: AsyncSession, *, branch_no: str) -> BranchSalaryBranchHeaderData:
    validate_branch_no(branch_no)
    exp_folder, liab_folder = await _branch_folders(db, branch_no)
    counts = dict((await db.execute(
        select(Account.parent_id, func.count(Account.id))
        .where(Account.parent_id.in_([exp_folder.id, liab_folder.id]), Account.is_leaf.is_(True))
        .group_by(Account.parent_id)
    )).all())
    fy = (await db.execute(select(FinancialYear).where(FinancialYear.is_active.is_(True)))).scalar_one_or_none()
    openings: dict[int, Decimal] = {}
    if fy:
        openings = dict((await db.execute(
            select(Account.parent_id, func.coalesce(func.sum(AccountOpeningBalance.opening_balance), ZERO))
            .join(Account, Account.id == AccountOpeningBalance.account_id)
            .where(Account.parent_id.in_([exp_folder.id, liab_folder.id]),
                   AccountOpeningBalance.sub_ledger_id.is_(None),
                   AccountOpeningBalance.financial_year_id == fy.id)
            .group_by(Account.parent_id)
        )).all())
    return BranchSalaryBranchHeaderData(
        branchNo=branch_no, branchName=exp_folder.name,
        expenseFolder=exp_folder.gl_code, liabilityFolder=liab_folder.gl_code,
        financialYear=fy.name if fy else "N/A",
        expenseLedgerCount=int(counts.get(exp_folder.id, 0)), liabilityLedgerCount=int(counts.get(liab_folder.id, 0)),
        expenseOpeningBalance=_q(openings.get(exp_folder.id)), liabilityOpeningBalance=_q(openings.get(liab_folder.id)),
    )


async def get_branch_entries(
    db: AsyncSession, *, branch_no: str, page: int, limit: int, from_date: date | None, to_date: date | None,
    search: str | None, head_no: str | None,
) -> BranchSalaryBranchEntriesData:
    """Every posting on the branch's salary ledgers, oldest first, a head's DR/CR pair kept together."""
    validate_branch_no(branch_no)
    _validate_dates(from_date, to_date)
    head_no = (head_no or "").strip() or None  # "headNo=" (empty) means no head filter
    if head_no is not None and not _HEAD_NO.match(head_no):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "HEAD_INVALID", "message": f"'{head_no}' is not a 3-digit head number, e.g. 001.",
                    "headNo": head_no},
        )
    exp_folder, liab_folder = await _branch_folders(db, branch_no)
    leaf_ids = await _branch_leaf_ids(db, exp_folder, liab_folder)
    q, posted = _entries_query(LedgerEntry.account_id.in_(leaf_ids or [-1]), from_date, to_date, search)
    if head_no:
        q = q.where(posted.gl_code.in_([f"{EXPENSE_ROOT}{branch_no}{head_no}", f"{LIABILITY_ROOT}{branch_no}{head_no}"]))

    total = await db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = (await db.execute(
        q.order_by(LedgerEntry.date.asc(), LedgerEntry.journal_entry_id.asc(), LedgerEntry.journal_line_id.asc())
        .offset((page - 1) * limit).limit(limit)
    )).all()

    entries = []
    for i, r in enumerate(rows, start=(page - 1) * limit + 1):
        is_dr = r.entry_type == "DR"
        entries.append(BranchSalaryBranchEntry(
            srNo=i, date=r.date,
            voucherType=_VOUCHER_TYPE_LABEL.get(r.voucher_type, r.voucher_type),
            voucherNo=r.voucher_number, status=r.status,
            sourceModule=r.source_module, sourceRef=r.source_ref_no,
            costCenter=f"{r.cc_name} ({r.cc_code})" if r.cc_code else None,
            headNo=r.gl_code[-3:], headName=head_name(r.ledger_name, exp_folder.name),
            glCode=r.gl_code, ledgerName=r.ledger_name, nature=r.nature,
            counterpartyLedger=f"{r.cp_name} ({r.cp_gl})" if r.cp_gl else None,
            narration=r.line_narration or r.narration,
            debit=_q(r.amount) if is_dr else None, credit=None if is_dr else _q(r.amount),
            ledgerBalance=format_balance(r.nature, Decimal(r.running_balance or 0)),
        ))
    return BranchSalaryBranchEntriesData(
        branchNo=branch_no, branchName=exp_folder.name, entries=entries,
        pagination=PaginationMeta.build(page=page, limit=limit, total=total),
    )


async def get_branch_footer(
    db: AsyncSession, *, branch_no: str, from_date: date | None, to_date: date | None,
) -> BranchSalaryBranchFooterData:
    """Totals by salary head and for the whole branch (same figures as the ledgers endpoint)."""
    data = await get_branch_ledgers(db, branch_no=branch_no, from_date=from_date, to_date=to_date)
    return BranchSalaryBranchFooterData(
        branchNo=data.branchNo, branchName=data.branchName, fromDate=from_date, toDate=to_date,
        heads=data.heads, totals=data.totals,
    )