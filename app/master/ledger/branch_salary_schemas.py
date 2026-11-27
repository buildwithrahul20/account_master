"""Branch-wise salary ledgers: X1001{bbb}{nnn} expense / L2002{bbb}{nnn} liability, bbb = 101..199.

Posted by erp_accounts' payroll branch salary lock JV (voucher JVF/{branch}/{MMYY}). Responses
follow the other ledger screens: header / entries / footer, plus a per-branch ledger list.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from app.master.ledger.schemas import PaginationMeta


class BranchSalaryLedgerItem(BaseModel):
    glCode: str
    name: str
    headNo: str
    nature: str                      # EXPENSE | LIABILITY
    totalDebit: Decimal = Field(decimal_places=2)
    totalCredit: Decimal = Field(decimal_places=2)
    closingBalance: str              # e.g. "12,51,587.00 DR"
    transactions: int


class BranchSalaryHeadTotal(BaseModel):
    """One salary head (same head number on both sides), e.g. 001 Basic Salary:
    X1001{bbb}001 expense and L2002{bbb}001 liability. Amounts are balances on the account's
    normal side (expense = DR - CR, liability = CR - DR); a negative amount is on the other side."""
    headNo: str
    headName: str
    expenseGl: str | None = None
    expenseAmount: Decimal = Field(decimal_places=2)
    liabilityGl: str | None = None
    liabilityAmount: Decimal = Field(decimal_places=2)
    transactions: int


class BranchSalaryTotals(BaseModel):
    totalExpense: Decimal = Field(decimal_places=2)      # sum of expense ledger balances = salary cost
    totalLiability: Decimal = Field(decimal_places=2)    # sum of liability ledger balances (clearing nets off)
    totalDebit: Decimal = Field(decimal_places=2)        # every DR posted on the branch's salary ledgers
    totalCredit: Decimal = Field(decimal_places=2)       # every CR posted on the branch's salary ledgers
    isBalanced: bool                                      # totalDebit == totalCredit
    headsWithPostings: int
    transactions: int


class BranchSalaryBranchHeaderData(BaseModel):
    branchNo: str
    branchName: str
    expenseFolder: str
    liabilityFolder: str
    financialYear: str
    expenseLedgerCount: int
    liabilityLedgerCount: int
    expenseOpeningBalance: Decimal = Field(decimal_places=2)    # active FY, sum over the branch's expense ledgers
    liabilityOpeningBalance: Decimal = Field(decimal_places=2)


class BranchSalaryBranchEntry(BaseModel):
    """One posting on any salary ledger of the branch, tagged with its salary head."""
    srNo: int
    date: date
    voucherType: str
    voucherNo: str
    status: str
    sourceModule: str | None = None
    sourceRef: str | None = None
    costCenter: str | None = None
    headNo: str
    headName: str
    glCode: str
    ledgerName: str
    nature: str                       # EXPENSE | LIABILITY
    counterpartyLedger: str | None = None
    narration: str | None = None
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    ledgerBalance: str                # running balance of that ledger after this posting


class BranchSalaryBranchEntriesData(BaseModel):
    branchNo: str
    branchName: str
    entries: list[BranchSalaryBranchEntry]
    pagination: PaginationMeta


class BranchSalaryBranchFooterData(BaseModel):
    branchNo: str
    branchName: str
    fromDate: date | None = None
    toDate: date | None = None
    heads: list[BranchSalaryHeadTotal]
    totals: BranchSalaryTotals


class BranchSalaryLedgersData(BaseModel):
    branchNo: str
    branchName: str
    fromDate: date | None = None
    toDate: date | None = None
    totalHeads: int                          # distinct salary heads (head no) of the branch
    totalLedgers: int                        # expenseLedgerCount + liabilityLedgerCount
    expenseLedgerCount: int
    liabilityLedgerCount: int
    heads: list[BranchSalaryHeadTotal]       # only heads that have postings in the period
    totals: BranchSalaryTotals
    expenseLedgers: list[BranchSalaryLedgerItem]
    liabilityLedgers: list[BranchSalaryLedgerItem]


class BranchSalaryBranch(BaseModel):
    branchNo: str
    branchName: str
    expenseFolder: str               # X1001{bbb}
    liabilityFolder: str             # L2002{bbb}


class BranchSalaryHeaderData(BaseModel):
    accountCode: str
    accountName: str
    branchNo: str
    branchName: str
    headNo: str
    accountType: str                 # "Expense Account" | "Liability Account"
    nature: str
    financialYear: str
    openingBalance: Decimal | None = Field(None, decimal_places=2)


class BranchSalaryEntry(BaseModel):
    srNo: int
    date: date
    voucherType: str
    voucherNo: str
    status: str
    sourceModule: str | None = None   # PAYROLL for salary lock JVs
    sourceRef: str | None = None      # LOCK-{payroll lock id}
    costCenter: str | None = None
    counterpartyLedger: str | None = None   # the other side of this line's pair
    narration: str | None = None
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    balanceFormatted: str


class BranchSalaryEntriesData(BaseModel):
    entries: list[BranchSalaryEntry]
    pagination: PaginationMeta


class BranchSalaryFooterData(BaseModel):
    totalDebit: Decimal = Field(decimal_places=2)
    totalCredit: Decimal = Field(decimal_places=2)
    closingBalance: str
    totalTransactions: int
