import math
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field


# ──────────────────────────────────────────────────────────────────────────────
# EP1 — GET /fixed-assets/{gl_code}/summary
# ──────────────────────────────────────────────────────────────────────────────
class FixedAssetHeaderDetails(BaseModel):
    assetCode: str
    assetCategory: str
    glAccountCode: str
    accountName: str
    depreciationRate: str        # formatted string: "40%"
    depreciationMethod: str      # WDV | SLM
    totalAssets: int
    activeAssets: int


class FixedAssetSummaryCards(BaseModel):
    totalPurchaseValue: Decimal = Field(..., decimal_places=2)
    accumulatedDepreciation: Decimal = Field(..., decimal_places=2)
    netBookValue: Decimal = Field(..., decimal_places=2)


class FixedAssetSummaryData(BaseModel):
    generatedAt: datetime
    currency: str
    headerDetails: FixedAssetHeaderDetails
    summaryCards: FixedAssetSummaryCards


# ──────────────────────────────────────────────────────────────────────────────
# EP2 — GET /fixed-assets/{gl_code}/entries
# ──────────────────────────────────────────────────────────────────────────────
class FixedAssetEntry(BaseModel):
    entryId: str
    assetId: str
    date: date
    voucherNo: str
    voucherLink: str | None = None
    assetTag: str | None = None
    description: str | None = None
    customer: str | None = None
    site: str | None = None
    state: str | None = None
    costCenter: str | None = None
    entryType: str
    purchaseValue: Decimal = Field(..., decimal_places=2)
    depreciation: Decimal = Field(..., decimal_places=2)
    netBookValue: Decimal = Field(..., decimal_places=2)
    entryStatus: str
    assetStatus: str
    attachments: int
    dataCompleteness: str


class PaginationMeta(BaseModel):
    page: int
    limit: int
    totalItems: int
    totalPages: int
    hasNextPage: bool
    hasPreviousPage: bool

    @classmethod
    def build(cls, page: int, limit: int, total: int) -> "PaginationMeta":
        total_pages = math.ceil(total / limit) if limit else 1
        return cls(
            page=page,
            limit=limit,
            totalItems=total,
            totalPages=total_pages,
            hasNextPage=page < total_pages,
            hasPreviousPage=page > 1,
        )


class FixedAssetEntriesData(BaseModel):
    entries: list[FixedAssetEntry]
    pagination: PaginationMeta


# ──────────────────────────────────────────────────────────────────────────────
# EP3 — GET /fixed-assets/entries/{entry_id}/details
# ──────────────────────────────────────────────────────────────────────────────
class AssetMetadata(BaseModel):
    glCode: str
    purchaseDate: date | None = None
    serialNumber: str | None = None   # null until the posting side populates it
    location: str | None = None       # null until the posting side populates it
    warranty: str | None = None       # null until the posting side populates it
    customer: str | None = None
    site: str | None = None
    state: str | None = None
    costCenter: str | None = None


class AdditionalInfo(BaseModel):
    vendorName: str | None = None
    invoiceNo: str | None = None      # source_ref_no from journal_entries
    department: str | None = None     # null until the posting side populates it
    custodian: str | None = None      # null until the posting side populates it
    insurance: str | None = None      # null until the posting side populates it
    amcStatus: str | None = None      # null until the posting side populates it
    approvedBy: str | None = None     # journal_entries.approved_by


class FinancialRules(BaseModel):
    salvageValue: Decimal | None = None     # null until the posting side populates it
    usefulLife: str | None = None           # "X Years" from asset_categories
    depreciationRate: str | None = None     # "X%" from asset_categories
    depreciationMethod: str | None = None   # WDV | SLM
    originalCost: Decimal | None = None
    accumulatedDep: Decimal | None = None


class AssetHistoryEvent(BaseModel):
    date: date
    action: str
    refId: str


class FixedAssetDetailsData(BaseModel):
    assetMetadata: AssetMetadata
    additionalInfo: AdditionalInfo
    financialRules: FinancialRules
    assetHistory: list[AssetHistoryEvent]
    narration: str | None = None
    remarks: str | None = None


# ──────────────────────────────────────────────────────────────────────────────
# EP4 — GET /employee-advances/{gl_code}/header
# ──────────────────────────────────────────────────────────────────────────────
class EmployeeOpeningBalance(BaseModel):
    amount: Decimal = Field(..., decimal_places=2)
    date: date
    type: str  # DR | CR


class EmployeeHeaderData(BaseModel):
    employeeId: str
    employeeName: str
    department: str | None
    reportingManager: str
    glAccountCode: str
    accountName: str
    financialYear: str
    period: str
    openingBalance: EmployeeOpeningBalance


# ──────────────────────────────────────────────────────────────────────────────
# EP5 — GET /employee-advances/{gl_code}/entries
# ──────────────────────────────────────────────────────────────────────────────
class EmployeeAdvanceEntry(BaseModel):
    id: str
    date: date
    voucherNo: str
    voucherLink: str | None = None
    entryType: str            # PAYMENT | RECEIPT
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    balance: Decimal = Field(..., decimal_places=2)
    balanceType: str          # DR | CR
    narration: str | None = None
    refNo: str | None = None
    counterparty: str | None = None
    approvedBy: str | None = None
    attachments: int
    costCenter: str | None = None
    customer: str | None = None
    site: str | None = None
    state: str | None = None


class EmployeeEntriesData(BaseModel):
    entries: list[EmployeeAdvanceEntry]
    pagination: PaginationMeta


# ──────────────────────────────────────────────────────────────────────────────
# EP6 — GET /employee-advances/{gl_code}/footer
# ──────────────────────────────────────────────────────────────────────────────
class EmployeeFooterData(BaseModel):
    totalDebit: Decimal = Field(..., decimal_places=2)
    totalCredit: Decimal = Field(..., decimal_places=2)
    closingBalance: Decimal = Field(..., decimal_places=2)
    closingBalanceType: str  # DR | CR


# ──────────────────────────────────────────────────────────────────────────────
# GET /employee-advances — Employee Advance Ledger List
# ──────────────────────────────────────────────────────────────────────────────
class EmployeeLedgerListItem(BaseModel):
    glCode: str
    employeeId: str
    employeeName: str
    department: str | None
    closingBalance: Decimal = Field(..., decimal_places=2)
    closingBalanceType: str  # DR | CR
    isActive: bool


class EmployeeLedgerListData(BaseModel):
    items: list[EmployeeLedgerListItem]
    pagination: PaginationMeta


# ──────────────────────────────────────────────────────────────────────────────
# Bank Ledger — Header
# ──────────────────────────────────────────────────────────────────────────────
class BankHeaderData(BaseModel):
    glAccountCode: str
    accountName: str
    bankName: str
    accountNumber: str
    ifscCode: str
    branch: str
    accountType: str | None = None
    financialYear: str
    openingBalance: Decimal = Field(..., decimal_places=2)


# ──────────────────────────────────────────────────────────────────────────────
# Bank Ledger — Entries
# ──────────────────────────────────────────────────────────────────────────────
class BankLedgerEntry(BaseModel):
    id: str
    date: date
    voucherNo: str
    voucherLink: str | None = None
    entryType: str               # RECEIPT | PAYMENT
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    balance: Decimal = Field(..., decimal_places=2)
    narration: str | None = None
    refNo: str
    counterparty: str
    approvedBy: str
    status: str
    costCenter: str
    customer: str
    site: str
    state: str


class BankEntriesData(BaseModel):
    entries: list[BankLedgerEntry]
    pagination: PaginationMeta


# ──────────────────────────────────────────────────────────────────────────────
# Bank Ledger — Footer
# ──────────────────────────────────────────────────────────────────────────────
class BankFooterData(BaseModel):
    totalDebit: Decimal = Field(..., decimal_places=2)
    totalCredit: Decimal = Field(..., decimal_places=2)
    closingBalance: Decimal = Field(..., decimal_places=2)


# ──────────────────────────────────────────────────────────────────────────────
# Prepaid Ledger — Entries (EP 5.3)
# ──────────────────────────────────────────────────────────────────────────────
class PrepaidLedgerEntry(BaseModel):
    id: str
    date: date
    voucherType: str                              # "Purchase" | "JV"
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    invoiceNo: str | None = None
    invoiceLink: str | None = None                # null when file is missing (EC-2)
    description: str | None = None
    vendor: str | None = None
    prepaidAmount: Decimal = Field(..., decimal_places=2)
    periodCovered: str                            # "Apr 2025 - Mar 2026"
    months: int
    monthlyAmort: Decimal = Field(..., decimal_places=2)
    counterparty: str | None = None
    customer: str | None = None
    site: str | None = None
    state: str | None = None
    costCenter: str | None = None
    approvedBy: str | None = None


class PrepaidEntriesData(BaseModel):
    entries: list[PrepaidLedgerEntry]
    pagination: PaginationMeta


# ──────────────────────────────────────────────────────────────────────────────
# Prepaid Ledger — Footer (EP 5.4)
# ──────────────────────────────────────────────────────────────────────────────
class PrepaidFooterData(BaseModel):
    totalDebit: Decimal = Field(..., decimal_places=2)
    totalCredit: Decimal = Field(..., decimal_places=2)
    remainingAssetBalance: Decimal = Field(..., decimal_places=2)


# ──────────────────────────────────────────────────────────────────────────────
# TDS Receivable Ledger (A3006XXX) — EP 6.2 Header
# ──────────────────────────────────────────────────────────────────────────────
class TdsReceivableHeaderData(BaseModel):
    glCode: str
    ledgerName: str
    parentAccount: str
    category: str
    financialYear: str
    openingBalance: Decimal = Field(..., decimal_places=2)


# ──────────────────────────────────────────────────────────────────────────────
# TDS Receivable Ledger — EP 6.3 Data Grid
# ──────────────────────────────────────────────────────────────────────────────
class TdsLedgerEntry(BaseModel):
    id: str
    date: date
    particulars: str | None = None
    clientName: str | None = None
    clientTAN: str | None = None
    clientPAN: str | None = None
    section: str | None = None
    voucherNo: str
    voucherLink: str | None = None
    quarter: str                               # Q1 | Q2 | Q3 | Q4
    grossAmount: Decimal = Field(..., decimal_places=2)
    tdsDebit: Decimal = Field(..., decimal_places=2)
    credit: Decimal = Field(..., decimal_places=2)
    runningBalance: Decimal = Field(..., decimal_places=2)


class TdsReceivableEntriesData(BaseModel):
    entries: list[TdsLedgerEntry]
    pagination: PaginationMeta


# ──────────────────────────────────────────────────────────────────────────────
# TDS Receivable Ledger — EP 6.4 Footer
# ──────────────────────────────────────────────────────────────────────────────
class TdsReceivableFooterData(BaseModel):
    totalGrossAmount: Decimal = Field(..., decimal_places=2)
    totalTdsDebit: Decimal = Field(..., decimal_places=2)
    totalCredit: Decimal = Field(..., decimal_places=2)
    closingRunningBalance: Decimal = Field(..., decimal_places=2)


# ──────────────────────────────────────────────────────────────────────────────
# Sundry Debtors (A3003XXX) — EP 7.2 Header
# ──────────────────────────────────────────────────────────────────────────────
class SundryDebtorHeaderData(BaseModel):
    clientCode: str
    clientName: str
    glAccountCode: str
    accountName: str
    gstin: str | None = None
    pan: str | None = None
    paymentTerms: str | None = None
    creditLimit: Decimal | None = Field(None, decimal_places=2)
    contactPerson: str | None = None
    phone: str | None = None
    email: str | None = None
    openingBalanceDate: str              # "01 Apr 2025"
    openingBalance: Decimal = Field(..., decimal_places=2)
    currentOutstanding: Decimal = Field(..., decimal_places=2)
    balanceType: str                     # "Debit Balance" | "Credit Balance"
    addressLocation: str | None = None


# ──────────────────────────────────────────────────────────────────────────────
# Sundry Debtors — EP 7.3 Data Grid
# ──────────────────────────────────────────────────────────────────────────────
class SundryDebtorEntry(BaseModel):
    id: str
    date: date
    voucherNo: str
    voucherLink: str | None = None
    entryType: str                        # "Sales Invoice" | "Receipt Entry" | etc.
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    balance: Decimal = Field(..., decimal_places=2)
    narration: str | None = None
    refNo: str | None = None
    costCenter: str | None = None
    site: str | None = None
    state: str | None = None
    approvedBy: str | None = None
    attachmentBundleUrl: str | None = None


class SundryDebtorEntriesData(BaseModel):
    entries: list[SundryDebtorEntry]
    pagination: PaginationMeta


# ──────────────────────────────────────────────────────────────────────────────
# Sundry Debtors — EP 7.4 Footer
# ──────────────────────────────────────────────────────────────────────────────
class SundryDebtorFooterData(BaseModel):
    totalDebit: Decimal = Field(..., decimal_places=2)
    totalCredit: Decimal = Field(..., decimal_places=2)
    closingOutstandingBalance: Decimal = Field(..., decimal_places=2)


# ──────────────────────────────────────────────────────────────────────────────
# GST Input Ledger (A3007XXX) — EP 8.2 Header
# ──────────────────────────────────────────────────────────────────────────────
class GstInputHeaderData(BaseModel):
    glCode: str
    ledgerName: str
    parentAccount: str
    category: str
    financialYear: str
    openingBalance: Decimal = Field(..., decimal_places=2)


# ──────────────────────────────────────────────────────────────────────────────
# GST Input Ledger — EP 8.3 Data Grid
# ──────────────────────────────────────────────────────────────────────────────
class GstInputEntry(BaseModel):
    id: str
    date: date
    voucherNo: str
    voucherLink: str | None = None
    description: str | None = None
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    balance: Decimal = Field(..., decimal_places=2)
    counterparty: str | None = None
    refNo: str | None = None          # Optional — not strictly required (EC: Ref No Forgiveness)
    costCenter: str | None = None
    customer: str | None = None
    site: str | None = None
    state: str | None = None
    approvedBy: str | None = None
    attachmentBundleUrl: str | None = None
    status: str


class GstInputEntriesData(BaseModel):
    entries: list[GstInputEntry]
    pagination: PaginationMeta


# ──────────────────────────────────────────────────────────────────────────────
# GST Input Ledger — EP 8.4 Footer
# ──────────────────────────────────────────────────────────────────────────────
class GstInputFooterData(BaseModel):
    totalDebit: Decimal = Field(..., decimal_places=2)
    totalCredit: Decimal = Field(..., decimal_places=2)
    closingTotalTaxAsset: Decimal = Field(..., decimal_places=2)


# ──────────────────────────────────────────────────────────────────────────────
# Conveyance Payable Ledger (L2001001) — EP 9.2 Header
# ──────────────────────────────────────────────────────────────────────────────
class ConveyancePayableHeaderData(BaseModel):
    glCode: str
    ledgerName: str
    parentAccount: str
    accountType: str
    financialYear: str
    openingBalance: Decimal = Field(..., decimal_places=2)


# ──────────────────────────────────────────────────────────────────────────────
# Conveyance Payable Ledger — EP 9.3 Data Grid
# ──────────────────────────────────────────────────────────────────────────────
class ConveyancePayableEntry(BaseModel):
    id: str
    date: date
    voucherNo: str
    voucherLink: str | None = None
    entryType: str                      # "Expense" | "Payment"
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    balance: Decimal = Field(..., decimal_places=2)
    narration: str | None = None
    claimId: str | None = None          # CONV-XXXXX; "-" for Payment rows
    period: str | None = None           # "May-24" (month of travel)
    counterparty: str | None = None
    approvedBy: str | None = None
    attachmentBundleUrl: str | None = None  # always null for Payment rows (EC-1)
    costCenter: str | None = None
    customer: str | None = None
    site: str | None = None
    state: str | None = None
    status: str                         # "Posted" | "Paid" | "Draft"


class ConveyancePayableEntriesData(BaseModel):
    entries: list[ConveyancePayableEntry]
    pagination: PaginationMeta


# ──────────────────────────────────────────────────────────────────────────────
# Conveyance Payable Ledger — EP 9.4 Footer
# ──────────────────────────────────────────────────────────────────────────────
class ConveyancePayableFooterData(BaseModel):
    totalPayments: Decimal = Field(..., decimal_places=2)
    totalClaims: Decimal = Field(..., decimal_places=2)
    totalVisits: str                     # count of expense (CR) entries as string
    closingOutstandingLiability: Decimal = Field(..., decimal_places=2)


# ──────────────────────────────────────────────────────────────────────────────
# Employee Reliever Account Ledger (L2001002) — EP 10.2 Header
# ──────────────────────────────────────────────────────────────────────────────
class EmployeeRelieverHeaderData(BaseModel):
    glCode: str
    ledgerName: str
    parentAccount: str
    accountType: str
    financialYear: str
    openingBalance: Decimal = Field(..., decimal_places=2)


# ──────────────────────────────────────────────────────────────────────────────
# Employee Reliever Account Ledger — EP 10.3 Data Grid
# ──────────────────────────────────────────────────────────────────────────────
class EmployeeRelieverEntry(BaseModel):
    id: str
    date: date
    voucherNo: str
    voucherLink: str | None = None
    entryType: str                         # "Expense" | "Payment"
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    balance: Decimal = Field(..., decimal_places=2)
    narration: str | None = None
    claimId: str | None = None             # REL-XXXXX; "-" for Payment rows
    period: str | None = None              # "Jun-24" (month duties occurred)
    counterparty: str | None = None
    approvedBy: str | None = None
    attachmentBundleUrl: str | None = None  # always null for Payment rows (EC-1)
    costCenter: str | None = None
    customer: str | None = None
    site: str | None = None
    state: str | None = None
    status: str                            # "Posted" | "Paid" | "Draft"


class EmployeeRelieverEntriesData(BaseModel):
    entries: list[EmployeeRelieverEntry]
    pagination: PaginationMeta


# ──────────────────────────────────────────────────────────────────────────────
# Employee Reliever Account Ledger — EP 10.4 Footer
# ──────────────────────────────────────────────────────────────────────────────
class EmployeeRelieverFooterData(BaseModel):
    totalPayments: Decimal = Field(..., decimal_places=2)
    totalClaims: Decimal = Field(..., decimal_places=2)
    closingOutstandingLiability: Decimal = Field(..., decimal_places=2)


class RelieverExpenseHeaderData(BaseModel):
    glAccountCode: str
    accountName: str
    accountType: str
    description: str
    financialYear: str
    period: str
    totalSites: int
    totalRelievers: int
    totalTransactions: int
    accountStatus: str
    currency: str
    costCenter: str
    openingBalance: Decimal = Field(..., decimal_places=2)
    openingBalanceDate: str
    openingBalanceType: str


class RelieverExpenseEntry(BaseModel):
    date: date
    voucherNo: str
    type: str
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    balance: str
    narration: str | None = None
    relieverName: str
    replacedEmployee: str | None = None
    site: str | None = None
    customer: str | None = None
    state: str | None = None
    days: int
    approvedBy: str | None = None


class RelieverExpenseEntriesData(BaseModel):
    entries: list[RelieverExpenseEntry]
    pagination: PaginationMeta


class RelieverExpenseFooterData(BaseModel):
    openingBalance: Decimal = Field(..., decimal_places=2)
    totalDebit: Decimal = Field(..., decimal_places=2)
    totalCredit: Decimal = Field(..., decimal_places=2)
    closingBalance: Decimal = Field(..., decimal_places=2)
    closingBalanceType: str


# ──────────────────────────────────────────────────────────────────────────────
# Salary & Compliance Liability Ledger (L2002XXX) — EP 11.2 Header
# ──────────────────────────────────────────────────────────────────────────────
class SalaryLiabilityHeaderData(BaseModel):
    accountName: str
    glCode: str
    openingBalance: str      # formatted as "0.00 CR"
    company: str
    fiscalPeriod: str
    currency: str
    accountType: str
    category: str


# ──────────────────────────────────────────────────────────────────────────────
# EP 11.3 — Salary & Compliance Data Grid
# ──────────────────────────────────────────────────────────────────────────────
class SalaryLiabilityEntry(BaseModel):
    srNo: int
    date: date
    voucherType: str                      # "JV" | "Payment"
    voucherNo: str
    costCenter: str | None = None
    department: str | None = None         # HR Module mapping (null until HR bridge is live)
    customer: str | None = None
    site: str | None = None
    state: str | None = None
    referenceDoc: str | None = None       # null for Payment rows (see spec §11.5)
    narration: str | None = None
    batch: str | None = None
    postedBy: str | None = None
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    counterparty: str | None = None
    runningBalance: str                   # formatted as "5614886.00 CR"


class SalaryLiabilityEntriesData(BaseModel):
    entries: list[SalaryLiabilityEntry]
    pagination: PaginationMeta


# ──────────────────────────────────────────────────────────────────────────────
# EP 11.4 — Salary & Compliance Footer
# ──────────────────────────────────────────────────────────────────────────────
class SalaryLiabilityFooterData(BaseModel):
    closingBalance: Decimal = Field(..., decimal_places=2)
    closingBalanceType: str               # always "Liability"
    totalPayable: Decimal = Field(..., decimal_places=2)
    pendingPayments: Decimal = Field(..., decimal_places=2)
    totalTransactions: int


# ──────────────────────────────────────────────────────────────────────────────
# TDS Payable Ledger (L2003XXX) — EP 12.2 Header
# ──────────────────────────────────────────────────────────────────────────────
class TdsPayableHeaderData(BaseModel):
    companyName: str
    tanNumber: str
    financialYear: str
    quarter: str                          # Q1 | Q2 | Q3 | Q4 (current Indian FY quarter)


# ──────────────────────────────────────────────────────────────────────────────
# EP 12.3 — TDS Payable Data Grid Entry (23 columns)
# ──────────────────────────────────────────────────────────────────────────────
class TdsPayableGridEntry(BaseModel):
    line: int
    postingDate: date
    voucherType: str                           # "JV" (vendor invoice) | "Payment" (challan)
    voucherNo: str
    reference: str | None = None
    particulars: str | None = None
    invoiceNo: str | None = None
    invoiceDate: date | None = None
    poNo: str | None = None
    tdsSection: str | None = None              # "194J" | "194C" etc.
    natureOfPayment: str | None = None
    grossAmount: Decimal = Field(..., decimal_places=2)
    taxableAmount: Decimal = Field(..., decimal_places=2)
    tdsRate: Decimal = Field(..., decimal_places=2)
    tdsDebit: Decimal | None = Field(None, decimal_places=2)   # Red — Challan paid to govt
    tdsCredit: Decimal | None = Field(None, decimal_places=2)  # Green — Vendor invoice booked
    netPayable: Decimal = Field(..., decimal_places=2)
    cumulativeBalance: Decimal = Field(..., decimal_places=2)
    vendorCode: str | None = None
    vendorName: str | None = None
    pan: str | None = None
    status: str                                # "Posted" | "Paid"
    remarks: str | None = None


class TdsPayableEntriesData(BaseModel):
    entries: list[TdsPayableGridEntry]
    pagination: PaginationMeta


# ──────────────────────────────────────────────────────────────────────────────
# EP 12.4 — TDS Payable Footer / Summary
# ──────────────────────────────────────────────────────────────────────────────
class TdsSectionItem(BaseModel):
    section: str
    amount: Decimal = Field(..., decimal_places=2)
    transactionCount: int


class MostCommonSection(BaseModel):
    section: str
    count: int


class TdsPayableFooterData(BaseModel):
    totalTransactions: int
    totalGrossAmount: Decimal = Field(..., decimal_places=2)
    totalTdsDeducted: Decimal = Field(..., decimal_places=2)   # sum of CR entries
    tdsPaidToGovt: Decimal = Field(..., decimal_places=2)      # sum of DR (challan) entries
    tdsOutstanding: Decimal = Field(..., decimal_places=2)     # deducted minus paid
    tdsSectionBreakdown: list[TdsSectionItem]
    mostCommonSection: MostCommonSection | None
    totalNetPayable: Decimal = Field(..., decimal_places=2)
    avgTdsPerTransaction: Decimal = Field(..., decimal_places=2)


# ──────────────────────────────────────────────────────────────────────────────
# Vendor Ledger (L2005) — EP 13.2 Header
# ──────────────────────────────────────────────────────────────────────────────
class VendorInfo(BaseModel):
    vendorCode: str
    vendorName: str
    gstin: str | None = None
    pan: str | None = None
    glAccountCode: str
    accountName: str
    tdsSection: str | None = None
    paymentTerms: str | None = None


class VendorBalances(BaseModel):
    openingBalance: Decimal = Field(..., decimal_places=2)
    openingBalanceType: str       # CR | DR
    currentOutstanding: Decimal = Field(..., decimal_places=2)
    currentOutstandingType: str   # CR | DR


class VendorSummary(BaseModel):
    totalInvoices: Decimal = Field(..., decimal_places=2)
    totalPayments: Decimal = Field(..., decimal_places=2)
    pendingInvoicesCount: int


class VendorHeaderData(BaseModel):
    vendorInfo: VendorInfo
    balances: VendorBalances
    summary: VendorSummary


# ──────────────────────────────────────────────────────────────────────────────
# Vendor Ledger — EP 13.3 Data Grid
# ──────────────────────────────────────────────────────────────────────────────
class VendorLedgerEntry(BaseModel):
    date: date
    voucherNo: str
    entryType: str                        # Invoice | Payment
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    balance: str                          # e.g. "50000.00 CR"
    narration: str | None = None
    invoice: str | None = None            # physical vendor invoice ref (source_ref_no)
    counterparty: str | None = None       # "GL_CODE - Account Name"
    type: str | None = None               # HK Materials | Fixed Assets | Uniforms | Rent | Other
    approvedBy: str | None = None
    attachments: str | None = None        # first attachment URL; null when none
    costCenter: str | None = None
    customer: str | None = None
    site: str | None = None
    state: str | None = None


class VendorEntriesData(BaseModel):
    entries: list[VendorLedgerEntry]
    pagination: PaginationMeta


# ──────────────────────────────────────────────────────────────────────────────
# Vendor Ledger — EP 13.4 Footer
# ──────────────────────────────────────────────────────────────────────────────
class VendorCategoryBreakdown(BaseModel):
    hkMaterials: Decimal = Field(..., decimal_places=2)
    fixedAssets: Decimal = Field(..., decimal_places=2)
    uniforms: Decimal = Field(..., decimal_places=2)
    rent: Decimal = Field(..., decimal_places=2)


class VendorFooterData(BaseModel):
    totalDebit: Decimal = Field(..., decimal_places=2)
    totalCredit: Decimal = Field(..., decimal_places=2)
    closingBalance: Decimal = Field(..., decimal_places=2)
    closingBalanceType: str       # CR | DR
    transactionCategoryBreakdown: VendorCategoryBreakdown


# ──────────────────────────────────────────────────────────────────────────────
# Statutory GST Payable (L3000 Series) — EP 14.2 Header
# ──────────────────────────────────────────────────────────────────────────────
class GstPayableHeaderData(BaseModel):
    ledgerName: str
    glAccountCode: str
    accountName: str
    financialYear: str
    period: str                  # e.g. "April 2026"
    ledgerType: str              # "Liability"
    category: str                # "Source of Funds"
    gstType: str                 # "CGST" | "SGST" | "IGST"
    rate: str                    # "9%" | "18%"
    openingBalance: Decimal = Field(..., decimal_places=2)
    currentBalance: Decimal = Field(..., decimal_places=2)
    balanceType: str             # "CR" | "DR"


# ──────────────────────────────────────────────────────────────────────────────
# EP 14.3 — Statutory GST Payable Data Grid
# ──────────────────────────────────────────────────────────────────────────────
class GstPayableEntry(BaseModel):
    date: date
    voucherNo: str
    entryType: str               # "Journal" | "Payment"
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    balance: str                 # e.g. "4500.00 CR"
    narration: str | None = None
    gstRate: str                 # "9%" | "18%"
    taxableAmount: Decimal = Field(..., decimal_places=2)
    invoiceNo: str | None = None
    counterparty: str | None = None
    siteLocation: str | None = None
    status: str


class GstPayableEntriesData(BaseModel):
    entries: list[GstPayableEntry]
    pagination: PaginationMeta


# ──────────────────────────────────────────────────────────────────────────────
# EP 14.4 — Statutory GST Payable Footer
# ──────────────────────────────────────────────────────────────────────────────
class GstPayableFooterData(BaseModel):
    totalDebit: Decimal = Field(..., decimal_places=2)
    totalCredit: Decimal = Field(..., decimal_places=2)
    outstandingLiability: Decimal = Field(..., decimal_places=2)
    transactionCount: int


# ──────────────────────────────────────────────────────────────────────────────
# Revenue / Direct Income Ledger (R1001XXX) — EP 15.3 Header
# ──────────────────────────────────────────────────────────────────────────────
class RevenueHeaderData(BaseModel):
    ledgerName: str
    glAccountCode: str
    accountName: str           # e.g. "HOUSE KEEPING CHARGES - DIRECT INCOME"
    financialYear: str
    period: str                # e.g. "April 2026"
    ledgerType: str            # always "Income"
    category: str              # always "Revenue - Operating Income"
    gstApplicable: bool        # false only for R1001002 (Exempt)


# ──────────────────────────────────────────────────────────────────────────────
# Revenue / Direct Income Ledger — EP 15.4 Data Grid
# ──────────────────────────────────────────────────────────────────────────────
class RevenueEntry(BaseModel):
    date: date
    voucher: str
    entryType: str             # Sales Invoice | Credit Note | Debit Note | Journal Entry
    credit: str                # formatted "850000.00" or "-" for debit rows
    debit: str                 # formatted "0.00" or "-" for credit rows
    balance: str               # running balance string e.g. "850000.00 CR"
    narration: str | None = None
    refNo: str | None = None
    counterparty: str | None = None
    type: str | None = None    # same as entryType (for frontend column aliasing)
    approvedBy: str | None = None
    attachments: int
    costCenter: str | None = None
    customer: str | None = None
    site: str | None = None
    state: str | None = None


class RevenueEntriesData(BaseModel):
    entries: list[RevenueEntry]
    pagination: PaginationMeta


# ──────────────────────────────────────────────────────────────────────────────
# Revenue / Direct Income Ledger — EP 15.5 Footer
# ──────────────────────────────────────────────────────────────────────────────
class RevenueFooterData(BaseModel):
    totalCredit: str           # e.g. "1306900.00"
    totalDebit: str            # e.g. "0.00"
    netRevenue: str            # totalCredit - totalDebit
    transactionCount: int
    avgTransactionValue: str   # netRevenue / transactionCount, or "0.00" when empty


# ──────────────────────────────────────────────────────────────────────────────
# Unified Internal Expense Ledger — EP 17.3 / 17.4 / 17.5
# Covers: Travel, Hotel Accommodation, Parking, Food & Refreshment
# ──────────────────────────────────────────────────────────────────────────────
class InternalExpenseStats(BaseModel):
    totalTransactions: int
    employees: int
    avgPerTransaction: str    # e.g. "₹514"
    settlements: int


class InternalExpenseHeaderData(BaseModel):
    expenseHeadCode: str
    expenseHeadName: str
    parentAccount: str
    accountType: str
    financialYear: str
    period: str
    costCenter: str
    department: str
    stats: InternalExpenseStats
    openingBalance: Decimal = Field(..., decimal_places=2)
    openingBalanceType: str
    periodExpenses: Decimal = Field(..., decimal_places=2)
    closingBalance: Decimal = Field(..., decimal_places=2)


class InternalExpenseEmployee(BaseModel):
    name: str
    id: str
    glCode: str | None = None
    email: str | None = None
    phone: str | None = None


class InternalExpenseEntry(BaseModel):
    date: date
    voucherNo: str
    entryType: str
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    balance: str
    narration: str | None = None
    settlementRef: str | None = None
    employee: InternalExpenseEmployee | None = None
    glAccount: str | None = None
    costCenter: str | None = None
    customer: str | None = None
    site: str | None = None
    state: str | None = None
    approvedBy: str | None = None
    attachments: int
    status: str
    rowType: str


class InternalExpenseEntriesData(BaseModel):
    entries: list[InternalExpenseEntry]
    pagination: PaginationMeta


class InternalExpenseFooterData(BaseModel):
    totalDebit: str      # e.g. "₹3,600.00"
    totalCredit: str
    closingBalance: str  # e.g. "₹3600.00 DR"


# ──────────────────────────────────────────────────────────────────────────────
# Rent Expense Ledger (X2001002002) — EP 22
# Served through the Unified Internal Expense route family (/expense/internal/{gl_code}/*)
# ──────────────────────────────────────────────────────────────────────────────

class RentExpenseStats(BaseModel):
    totalTransactions: int
    settlements: int
    avgPerTransaction: str    # e.g. "₹29,166.67"
    sitesUtilized: int


class RentExpenseHeaderData(BaseModel):
    glCode: str
    ledgerName: str
    parentAccount: str
    parentCode: str
    accountCategory: str
    accountType: str
    debitCreditNature: str
    financialYear: str
    period: str
    costCenter: str
    department: str
    openingBalance: Decimal = Field(..., decimal_places=2)
    openingBalanceType: str
    periodExpenses: Decimal = Field(..., decimal_places=2)
    closingBalance: Decimal = Field(..., decimal_places=2)
    stats: RentExpenseStats


class RentExpenseVendor(BaseModel):
    name: str
    id: str


class RentExpenseEntry(BaseModel):
    id: str
    date: date
    voucherNo: str
    voucherLink: str | None = None
    entryType: str                          # "Expense" | "Settlement" | "opening"
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    balance: Decimal = Field(..., decimal_places=2)
    balanceType: str                        # "DR" | "CR"
    narration: str | None = None
    claimId: str | None = None              # rent voucher / site agreement ref; "-" when unavailable
    vendor: RentExpenseVendor | None = None
    period: str | None = None               # "May-25"
    counterparty: str | None = None
    approvedBy: str | None = None
    attachmentBundleUrl: str | None = None
    costCenter: str | None = None
    customer: str | None = None
    site: str | None = None
    state: str | None = None
    status: str                             # "Posted" | "Approved" | "Reversed" | "Draft"
    rowType: str                            # "opening" | "normal"


class RentExpenseEntriesData(BaseModel):
    entries: list[RentExpenseEntry]
    pagination: PaginationMeta


class RentExpenseFooterData(BaseModel):
    totalDebit: Decimal = Field(..., decimal_places=2)
    totalCredit: Decimal = Field(..., decimal_places=2)
    netExpenseAmount: Decimal = Field(..., decimal_places=2)
    closingBalance: str                     # e.g. "₹3,50,000.00 DR"
    totalVouchersProcessed: int
    totalReversals: int


# ──────────────────────────────────────────────────────────────────────────────
# HK Materials Expense Ledger (X1001004001) — EP 18
# ──────────────────────────────────────────────────────────────────────────────

class HkMaterialsSummary(BaseModel):
    totalExpenses: str       # "₹21,400"
    totalReversals: str      # "₹0"
    netExpense: str          # "₹21,400"
    transactionCount: int


class HkMaterialsHeaderData(BaseModel):
    accountCode: str
    accountName: str
    accountType: str
    category: str
    parentAccount: str
    currentBalance: str      # "21400.00 DR"
    summary: HkMaterialsSummary


class HkMaterialsEntry(BaseModel):
    date: date
    voucherNo: str
    entryType: str           # "Expense" | "Reversal" | "Journal"
    particulars: str         # "To CleanCo Suppliers Pvt Ltd"
    voucherType: str         # "Purchase Voucher"
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    balance: str             # "12500.00 DR"
    vendorName: str | None = None
    invoiceNumber: str | None = None
    costCenter: str | None = None
    customer: str | None = None
    site: str | None = None
    state: str | None = None


class HkMaterialsTotals(BaseModel):
    totalDebit: str          # "21400.00"
    totalCredit: str         # "0.00"
    closingBalance: str      # "21400.00 DR"


class HkMaterialsEntriesData(BaseModel):
    entries: list[HkMaterialsEntry]
    pagination: PaginationMeta
    totals: HkMaterialsTotals


# ──────────────────────────────────────────────────────────────────────────────
# Salary & Wages Expense Ledger (X2001001001) — EP 19
# ──────────────────────────────────────────────────────────────────────────────

class SalaryWagesHeaderData(BaseModel):
    accountCode: str
    accountName: str
    subText: str
    accountType: str
    financialYear: str
    openingBalance: Decimal | None = Field(None, decimal_places=2)


class SalaryWagesEntry(BaseModel):
    srNo: int
    date: date
    voucherType: str
    voucherNo: str
    costCenter: str | None = None
    department: str | None = None
    customer: str | None = None
    site: str | None = None
    state: str | None = None
    counterpartyLedger: str | None = None   # e.g. "SALARY PAYABLE (L2002001)"
    approvedBy: str | None = None
    paymentMode: str | None = None
    narration: str | None = None
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    balanceFormatted: str


class SalaryWagesEntriesData(BaseModel):
    entries: list[SalaryWagesEntry]
    pagination: PaginationMeta


class SalaryWagesFooterData(BaseModel):
    closingBalance: str     # e.g. "11,835,164.00 DR"
    totalTransactions: int
    totalExpense: str       # raw numeric string e.g. "11835164"
    totalCredit: str        # e.g. "₹ 0"


# ──────────────────────────────────────────────────────────────────────────────
# Conveyance Expense Ledger (X2001003) — EP 21
# ──────────────────────────────────────────────────────────────────────────────

class ConveyanceExpenseStats(BaseModel):
    totalTransactions: int
    settlements: int
    avgPerTransaction: str    # e.g. "₹2,604.17"
    employeesUtilized: int


class ConveyanceExpenseHeaderData(BaseModel):
    glCode: str
    ledgerName: str
    parentAccount: str
    parentCode: str
    accountCategory: str
    accountType: str
    debitCreditNature: str
    financialYear: str
    period: str
    costCenter: str
    department: str
    openingBalance: Decimal = Field(..., decimal_places=2)
    openingBalanceType: str
    periodExpenses: Decimal = Field(..., decimal_places=2)
    closingBalance: Decimal = Field(..., decimal_places=2)
    stats: ConveyanceExpenseStats


class ConveyanceExpenseEmployee(BaseModel):
    name: str
    id: str


class ConveyanceExpenseEntry(BaseModel):
    id: str
    date: date
    voucherNo: str
    voucherLink: str | None = None
    entryType: str                          # "Expense" | "Settlement" | "opening"
    debit: Decimal | None = Field(None, decimal_places=2)
    credit: Decimal | None = Field(None, decimal_places=2)
    balance: Decimal = Field(..., decimal_places=2)
    balanceType: str                        # "DR" | "CR"
    narration: str | None = None
    claimId: str | None = None              # CONV-XXXXX; "-" when unavailable
    employee: ConveyanceExpenseEmployee | None = None
    period: str | None = None               # "May-24"
    counterparty: str | None = None
    approvedBy: str | None = None
    attachmentBundleUrl: str | None = None
    costCenter: str | None = None
    customer: str | None = None
    site: str | None = None
    state: str | None = None
    status: str                             # "Posted" | "Reversed" | "Draft"
    rowType: str                            # "opening" | "normal"


class ConveyanceExpenseEntriesData(BaseModel):
    entries: list[ConveyanceExpenseEntry]
    pagination: PaginationMeta


class ConveyanceExpenseFooterData(BaseModel):
    totalDebit: Decimal = Field(..., decimal_places=2)
    totalCredit: Decimal = Field(..., decimal_places=2)
    netExpenseAmount: Decimal = Field(..., decimal_places=2)
    closingBalance: str                     # e.g. "₹125,000.00 DR"
    totalClaimsProcessed: int
    totalReversals: int
