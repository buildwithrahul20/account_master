from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

AccountType = Literal["ROOT", "FOLDER", "SUBFOLDER", "SUB_SUBFOLDER", "ACCOUNT"]
Nature = Literal["ASSET", "LIABILITY", "EQUITY", "REVENUE", "EXPENSE"]

# ──────────────────────────────────────────────────────────────────────────────
# EP1 — GET /accounts/summary
# ──────────────────────────────────────────────────────────────────────────────
class AccountSummaryResponse(BaseModel):
    totalAccounts: int
    rootAccounts: int
    folderAccounts: int
    subfolderAccounts: int
    subSubfolderAccounts: int
    leafAccounts: int
    activeAccounts: int
    inactiveAccounts: int
    totalEntries : int


# ──────────────────────────────────────────────────────────────────────────────
# EP2 — GET /accounts (list)
# ──────────────────────────────────────────────────────────────────────────────
class AccountListItem(BaseModel):
    id: int
    code: str          # gl_code
    name: str
    type: AccountType  # account_type
    parentCode: str | None
    nature: Nature
    isLeaf: bool
    isActive: bool
    hasChildren: bool
    hasSubLedgers: bool
    subLedgerCount: int
    isSubLedger: bool = False   # True when this row is a SubLedger (employee/vendor/client), not an Account
    entityType: str | None = None  # EMPLOYEE | CLIENT | VENDOR — set only when isSubLedger
    balance: int
    createdAt: datetime
    updatedAt: datetime


class AccountListResponse(BaseModel):
    items: list[AccountListItem]
    currentPage: int
    totalPages: int
    totalItems: int
    limit: int
    hasNextPage: bool
    hasPreviousPage: bool


# ──────────────────────────────────────────────────────────────────────────────
# EP3 — GET /accounts/types
# ──────────────────────────────────────────────────────────────────────────────
class AccountTypeOption(BaseModel):
    value: AccountType
    label: str
    description: str
    isPostable: bool


# ──────────────────────────────────────────────────────────────────────────────
# EP4 — GET /accounts/generate-code
# ──────────────────────────────────────────────────────────────────────────────
class GenerateCodeResponse(BaseModel):
    proposedCode: str
    parentCode: str
    type: AccountType
    suffixLength: int
    message: str


# ──────────────────────────────────────────────────────────────────────────────
# EP5 — POST /accounts (create)
# ──────────────────────────────────────────────────────────────────────────────
class CreateAccountRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    parentCode: str = Field(..., description="gl_code of the parent account")
    type: Literal["FOLDER", "SUBFOLDER", "SUB_SUBFOLDER", "ACCOUNT"]


class AccountDetailResponse(BaseModel):
    id: int
    code: str
    name: str
    type: AccountType
    parentCode: str | None
    nature: Nature
    isLeaf: bool
    isActive: bool
    createdAt: datetime
    updatedAt: datetime


# ──────────────────────────────────────────────────────────────────────────────
# EP6 — GET /accounts?targetType=... (eligible parents)
# ──────────────────────────────────────────────────────────────────────────────
class EligibleParentItem(BaseModel):
    id: int
    code: str
    name: str
    type: AccountType
    parentCode: str | None
    isPostable: bool


class EligibleParentsPagination(BaseModel):
    currentPage: int
    totalPages: int
    totalItems: int
    limit: int


class EligibleParentsResponse(BaseModel):
    accounts: list[EligibleParentItem]
    pagination: EligibleParentsPagination


# ──────────────────────────────────────────────────────────────────────────────
# EP7 — PUT /accounts/:id (update / rename)
# ──────────────────────────────────────────────────────────────────────────────
class UpdateAccountRequest(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=150)
    type: AccountType | None = None          # accepted but immutable — validated against current
    parentCode: str | None = None


class UpdateAccountResponse(BaseModel):
    id: int
    code: str
    name: str
    type: AccountType
    parentCode: str | None
    updatedAt: datetime


# ──────────────────────────────────────────────────────────────────────────────
# EP8 — DELETE /accounts/:id
# ──────────────────────────────────────────────────────────────────────────────
class DeleteAccountResponse(BaseModel):
    deletedCount: int
    message: str
