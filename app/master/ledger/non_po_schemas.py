"""Non-PO ledgers (spec §23): X2003001 Non-PO Expense and L2001003 Non-PO Liability.

Both ledgers share one shape: a summary (header details, summary cards, filter options) and a
paginated entries grid. Expense rows also carry expenseType; liability rows do not.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.master.ledger.schemas import PaginationMeta


class NonPoHeaderDetails(BaseModel):
    glCode: str
    parentGl: str | None = None
    accountName: str
    accountType: str                      # "Expense (P&L)" | "Current Liability"
    financialYear: str | None = None      # "FY 2026-27"
    period: str | None = None             # "Apr 2026 - Mar 2027"
    openingBalanceDate: date | None = None
    status: str                           # "Active" | "Inactive"
    description: str
    totalSites: int
    totalTransactions: int


class NonPoSummaryCards(BaseModel):
    openingBalance: Decimal = Field(..., decimal_places=2)
    totalDebit: Decimal = Field(..., decimal_places=2)
    totalCredit: Decimal = Field(..., decimal_places=2)
    closingBalance: Decimal = Field(..., decimal_places=2)
    balanceType: str                      # "DR" | "CR"


class NonPoFilterOptions(BaseModel):
    costCenters: list[str]
    siteStates: list[str]


class NonPoSummaryData(BaseModel):
    generatedAt: datetime
    currency: str
    headerDetails: NonPoHeaderDetails
    summaryCards: NonPoSummaryCards
    filterOptions: NonPoFilterOptions


class NonPoLiabilityEntry(BaseModel):
    entryId: str
    date: date
    voucherNo: str
    voucherLink: str | None = None        # always null until signed document URLs exist
    claimId: str | None = None
    entryType: str
    rowType: str                          # "opening" | "normal"
    costCenter: str | None = None
    site: str | None = None
    siteState: str | None = None
    billable: str | None = None           # "Yes" | "No"; null when the claim is not linked
    clientId: str | None = None
    clientName: str | None = None
    beneficiary: str | None = None
    debit: Decimal = Field(..., decimal_places=2)
    credit: Decimal = Field(..., decimal_places=2)
    balance: Decimal = Field(..., decimal_places=2)
    balanceType: str                      # "DR" | "CR"
    narration: str | None = None
    approvedBy: str | None = None
    entryStatus: str
    attachments: int
    dataCompleteness: str                 # "FULL" | "PARTIAL"


class NonPoExpenseEntry(NonPoLiabilityEntry):
    expenseType: str | None = None


class NonPoEntriesData(BaseModel):
    entries: list[NonPoExpenseEntry | NonPoLiabilityEntry]
    pagination: PaginationMeta
