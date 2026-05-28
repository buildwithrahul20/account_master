# Plan: Account Master + Accounts Module Setup & First 10 Endpoints

## Context

We need to build 2 new FastAPI backend apps for the iSmart ERP system:
1. **Account Master** (`accountMaster/`) — The foundational module: Chart of Accounts (COA), GL codes, ledger entries, vouchers. Every other module posts transactions here.
2. **Accounts Module** (`accounts/`) — Business workflows (advance requests, settlements, invoice processing, etc.) that post transactions into the Account Master.

**Primary objective**: Deliver the first 10 endpoints of the Accounts Module (Employee Advance Request EP1-10). But the Account Master app and its DB tables must exist first since the Accounts module posts to it (starting at EP12).

**Important**: EP1-10 are purely workflow endpoints (submit, list, approve, reject). They do NOT post any transactions to the Account Master. Accounting posting begins at EP12 (AE approve), which debits the Employee Advance GL and credits the Bank GL. So for EP1-10, we need the Account Master app and tables to exist, but no specific ledger paths are mandatory yet.

---

## Confirmed Design Decisions

| Decision | Choice |
|----------|--------|
| API path prefix | Procurement-style: `/api/account-master/...`, `/api/accounts/...` |
| Virtual environments | Separate `.venv` per app |
| Ports | Account Master = **8002**, Accounts = **8003** |
| Table prefixes | `acm_` for Account Master, `acc_` for Accounts |
| Database | Single shared DB (`smarterp`) — all 4 apps connect to same DB |
| Auth | **Single `users` table (auth only) + role-based JWT** — shared across all modules, shared JWT secret |
| Org hierarchy | **Deferred** — not in scope. V1 uses pool-based approvals (any MANAGER sees all pending manager-approvals, etc.). Replaced later when client data source is known |
| Cross-app communication | **Direct DB access** — Accounts app reads/writes `acm_*` tables directly (no HTTP) |
| Node types | **3 simplified types**: ROOT, GROUP, LEDGER (replaces spec's 7 levels) |
| COA seed | **4 ROOT accounts only** (A, L, R, X). All other accounts created on-demand via APIs or by Accounts module |
| GL code convention | **Uniform hierarchical**: GROUP always adds 2 digits, LEDGER always adds 4 digits |
| Voucher lifecycle | **DRAFT → SUBMITTED → POSTED** (approval = posting, same action). Approval metadata recorded in `approved_by` / `approved_at`. Vouchers created by Accounts module (EP12) are written directly as POSTED since approval already happened in `acc_advance_requests` |
| Bank master | **Separate `acm_banks` table** — LEDGER row + metadata (IFSC, branch, account number) |
| API logs | **Single shared `api_logs` table** — all 3 backend apps (procurement, account-master, accounts) write here with a `module` column. Procurement migrates its `proc_api_logs` over. Commercial is untouched (their dev handles separately) |

---

## Node Types (Simplified to 3)

| Type | Postable? | Purpose | Example |
|------|-----------|---------|---------|
| **ROOT** | ❌ | Top-level category. Exactly 4 exist, seeded once, never created via API. | `A` (Asset), `L` (Liability), `R` (Revenue), `X` (Expense) |
| **GROUP** | ❌ | Intermediate folder. Holds other GROUPs or LEDGERs. Unlimited depth. | `A01` (Current Assets), `A0102` (Bank Accounts) |
| **LEDGER** | ✅ | Leaf node. Vouchers post here only. Has balance, debit/credit movement. | `A01020001` (HDFC Bank A/c), `A03020001` (employee advance ledger) |

**Rules**:
- Vouchers can ONLY reference accounts where `type = LEDGER` (enforced at voucher line insert)
- A GROUP cannot have voucher lines pointing to it
- A GROUP can be converted to LEDGER only if it has zero children (and vice versa)
- Balance on a GROUP = recursive sum of all descendant LEDGER balances

### What the full tree looks like in `acm_accounts` rows

```
code       | type   | parent | name                     | normal_bal | entity_type | entity_id
-----------+--------+--------+--------------------------+------------+-------------+----------
A          | ROOT   | NULL   | Assets                   | DR         | NULL        | NULL
A01        | GROUP  | A      | Current Assets           | DR         | NULL        | NULL
A0102      | GROUP  | A01    | Bank Accounts            | DR         | NULL        | NULL
A01020001  | LEDGER | A0102  | HDFC Bank — Main         | DR         | NULL        | NULL
A01020002  | LEDGER | A0102  | PNB Bank — Savings       | DR         | NULL        | NULL
A03        | GROUP  | A      | Loans & Advances         | DR         | NULL        | NULL
A0302      | GROUP  | A03    | Advances to Employees    | DR         | NULL        | NULL
A03020001  | LEDGER | A0302  | Advance to John Doe      | DR         | EMPLOYEE    | EMP0001
A03020002  | LEDGER | A0302  | Advance to Jane Smith    | DR         | EMPLOYEE    | EMP0002
L          | ROOT   | NULL   | Liabilities              | CR         | NULL        | NULL
L01        | GROUP  | L      | Current Liabilities      | CR         | NULL        | NULL
L0101      | GROUP  | L01    | Trade Payables           | CR         | NULL        | NULL
L01010001  | LEDGER | L0101  | Creditor — Acme Corp     | CR         | VENDOR      | VEN0001
R          | ROOT   | NULL   | Revenue                  | CR         | NULL        | NULL
X          | ROOT   | NULL   | Expenses                 | DR         | NULL        | NULL
```

One flat table. The entire tree is captured by `parent_code` self-reference.

---

## GL Code Convention (Uniform Hierarchical)

### Structure
```
ROOT:    1 uppercase letter             → A, L, R, X
GROUP:   Parent + 2 zero-padded digits  → A01, A0102, A010203...
LEDGER:  Parent + 4 zero-padded digits  → A01020001 (HDFC Bank), A03020001 (employee advance)
```

**One rule per node type**:
- Creating a GROUP → always appends 2 digits
- Creating a LEDGER → always appends 4 digits

4-digit ledger suffix accommodates up to 9999 ledgers per parent — sufficient for entity-linked ledgers (employees, vendors) which may scale into thousands.

### Rules
1. **Auto-generated**: Backend generates GL code atomically at create time (no user input ever)
2. **Immutable**: GL code can NEVER be changed once assigned
3. **Never reused**: Deleted codes are retired permanently — track max sequence in a side table, not count of children
4. **Unique**: No two accounts share the same code (DB unique constraint)
5. **Hierarchical**: Reading left-to-right traces ancestry; a child's code always begins with its parent's code

### Auto-Generation Algorithm
```python
def generate_next_code(parent_code: str, new_type: str, db) -> str:
    # Uniform rule: suffix length depends on the CHILD's type, not the parent
    suffix_len = 2 if new_type == 'GROUP' else 4  # LEDGER = 4

    # Read max sequence from side table (acm_code_sequences) — NOT count of children,
    # so deletions don't recycle codes.
    seq_row = db.query(AcmCodeSequence).filter_by(
        parent_code=parent_code, suffix_len=suffix_len
    ).with_for_update().first()
    if seq_row is None:
        next_seq = 1
        db.add(AcmCodeSequence(parent_code=parent_code, suffix_len=suffix_len, last_seq=1))
    else:
        next_seq = seq_row.last_seq + 1
        seq_row.last_seq = next_seq

    return f"{parent_code}{next_seq:0{suffix_len}d}"
```

Note: a single GROUP can contain both sub-GROUPs and LEDGERs, so the sequence counter is keyed by `(parent_code, suffix_len)` to keep the two namespaces independent.

### Entity-to-LEDGER Mapping
LEDGERs that represent a specific employee/vendor/client carry two extra columns on `acm_accounts`:
- `entity_type`: `EMPLOYEE` | `VENDOR` | `CLIENT` (nullable)
- `entity_id`: external ID (e.g., employee code `EMP00123`, vendor code `VEN0001`)

This lets us look up a ledger by entity in one query without parsing the GL code:
```python
ledger = await db.execute(
    select(AcmAccount).where(
        AcmAccount.entity_type == 'EMPLOYEE',
        AcmAccount.entity_id == employee_id,
    )
).scalar_one_or_none()
```

If no ledger exists for an entity, the Accounts module **auto-creates one** under a known parent GROUP (e.g., `A0302` = "Employee Advances") at the moment it's first needed (EP12).

---

## COA Seed Strategy

**Seed only the 4 ROOT accounts.** Everything else is created on-demand:
- Manually via the Create Account API (e.g., the Frontend admin builds out groups/ledgers as needed)
- Automatically by the Accounts module (e.g., employee advance ledgers auto-created at EP12)

| Code | Name | Normal Balance |
|------|------|----------------|
| `A` | Assets | DR |
| `L` | Liabilities | CR |
| `R` | Revenue | CR |
| `X` | Expenses | DR |

**Why not import the Maxus Excel?**
- The Excel uses a different code convention (Maxus codes)
- Most Excel rows are zero-balance — they're noise
- Importing partial data risks confusion between our scheme and Maxus's
- Cleaner to start fresh; users can re-create what they actually need

**Migration of opening balances** (if/when required) can be a separate one-off script later — not part of the initial setup.

**Note on EP12 prerequisites**: Before EP12 can run end-to-end in testing, the user/admin will manually create (via Phase 2 APIs):
- A GROUP `A03` (Loans & Advances), then `A0302` (Employee Advances)
- A few bank LEDGERs under `A0102` (Bank Accounts), e.g., HDFC, PNB, Cash-in-Hand
- Matching `acm_banks` rows for each bank LEDGER (with IFSC, branch, account number)
- An expense LEDGER for advance write-offs if needed

Auto-creation of per-employee LEDGERs under `A0302` happens inside EP12.

---

## Phase 0: Account Master App Skeleton

**Goal**: Bootable FastAPI app on port 8002 with auth, logging, shared utilities.

### Directory structure
```
accountMaster/
├── run.py                              # Windows entry (port 8002)
├── requirements.txt
├── .env / .env.example
├── alembic.ini
├── alembic/
│   ├── env.py
│   └── versions/
├── seed_coa.py                         # One-time COA seed script
├── app/
│   ├── __init__.py
│   ├── main.py                         # FastAPI app, routers, exception handlers
│   ├── config.py                       # Pydantic BaseSettings
│   ├── database.py                     # Async engine, session, Base, get_db()
│   ├── auth/
│   │   ├── __init__.py
│   │   ├── dependencies.py             # JWT create/verify, get_current_user
│   │   ├── router.py                   # POST /auth/login
│   │   └── schemas.py                  # LoginRequest, TokenResponse, TokenPayload
│   ├── logging/
│   │   ├── __init__.py
│   │   ├── models.py                   # ApiLog (table: api_logs, shared)
│   │   ├── middleware.py               # RequestLoggingMiddleware — writes module="ACCOUNT_MASTER"
│   │   └── schemas.py
│   └── shared/
│       ├── __init__.py
│       ├── schemas.py                  # ApiResponse, success_response()
│       └── pagination.py              # paginate() helper
```

### Key files (copied from procurement, adapted):
- `run.py` → same WindowsSelectorEventLoopPolicy, default port 8002
- `app/main.py` → docs at `/account-master/docs`, health at `/account-master/health`
- `app/config.py` → same settings minus MinIO
- `app/database.py` → exact copy (same DB URL)
- `app/auth/*` → exact copy (same JWT secret)
- `app/shared/*` → exact copy
- `app/logging/*` → writes to shared table `api_logs` (class `ApiLog`), sets `module="ACCOUNT_MASTER"` in middleware
- `app/auth/dependencies.py` → adds `require_role(*roles)` dependency for RBAC (ADMIN / MANAGER / VP_OPS / AE / EMPLOYEE / VENDOR)
- `requirements.txt` → same as procurement minus minio/fpdf2, plus `tzdata>=2024.1`

---

## Phase 1: Account Master DB Tables + Migration + ROOT Seed

**Goal**: Create core tables and seed the 4 ROOT accounts.

### Table: `acm_accounts` (Chart of Accounts — minimal)
| Column | Type | Notes |
|--------|------|-------|
| code | String(50) | **PK** — GL code is the natural key |
| name | String(255) | Account name |
| type | String(20) | ROOT / GROUP / LEDGER |
| parent_code | String(50) | FK self-ref → acm_accounts.code, nullable (null only for ROOT) |
| normal_balance | String(2) | DR or CR (inherited from ROOT, can be overridden for LEDGER) |
| entity_type | String(20) | EMPLOYEE / VENDOR / CLIENT — only for LEDGERs tied to a specific entity. Nullable |
| entity_id | String(50) | External entity ID (e.g., `EMP00123`, `VEN0001`). Nullable. Indexed |
| is_active | Boolean | Default True |
| created_at | DateTime(tz) | UTC default |
| updated_at | DateTime(tz) | UTC default, onupdate |

Dropped vs earlier draft: `is_postable` (derivable from `type='LEDGER'`), `is_entity_container` (no longer needed — uniform GL-code rule), `opening_balance_debit/credit` (not importing Maxus).

Constraints:
- UNIQUE (`entity_type`, `entity_id`) WHERE both NOT NULL — one ledger per entity
- CHECK: `entity_type` and `entity_id` both null OR both not null
- CHECK: voucher lines (see `acm_voucher_lines` FK) reference only rows where `type='LEDGER'`

### Table: `acm_code_sequences` (Atomic counter for GL-code generation)
| Column | Type | Notes |
|--------|------|-------|
| parent_code | String(50) | Part of composite PK, FK → acm_accounts.code |
| suffix_len | Integer | Part of composite PK (2 for GROUP children, 4 for LEDGER children) |
| last_seq | Integer | Last allocated suffix number — never decremented |

### Table: `acm_banks` (Bank master — one row per bank LEDGER)
| Column | Type | Notes |
|--------|------|-------|
| bank_code | String(50) | PK — business identifier, e.g., `BNK0001` |
| gl_code | String(50) | FK → acm_accounts.code (must be LEDGER under `A01` sub-tree), UNIQUE |
| bank_name | String(255) | Display name, e.g., "HDFC Bank — Main" |
| account_number | String(50) | Bank account number |
| ifsc_code | String(20) | IFSC |
| branch | String(255) | Branch name |
| is_active | Boolean | Default True |
| created_at / updated_at | DateTime(tz) | |

Purpose: EP12 (and future payment workflows) pick a bank from this table. `acm_banks.gl_code` tells the voucher posting logic which LEDGER to credit.

### Table: `acm_vouchers` (Transaction headers — for EP12+)
| Column | Type | Notes |
|--------|------|-------|
| id | UUID | PK |
| voucher_no | String(50) | Unique, format per voucher_type |
| voucher_type | String(30) | JOURNAL_VOUCHER / PAYMENT_VOUCHER / PURCHASE_VOUCHER / SALES_VOUCHER / RECEIPT_VOUCHER |
| transaction_date | Date | Must be ≤ today |
| narration | Text | Nullable |
| status | String(20) | **DRAFT / SUBMITTED / POSTED** (APPROVED and POSTED collapsed — approval is the posting action) |
| total_debit | Numeric(15,2) | Must equal total_credit |
| total_credit | Numeric(15,2) | Must equal total_debit |
| source_module | String(50) | ACCOUNTS, PROCUREMENT, BILLING, etc. |
| source_ref_id | String(100) | Reference back to originating document |
| created_by | String(20) | FK→users.user_id. Nullable |
| approved_by | String(20) | FK→users.user_id. Nullable until POSTED. Identical to posted_by |
| created_at | DateTime(tz) | |
| approved_at | DateTime(tz) | Nullable until POSTED. Identical to posted_at |

Columns `posted_by` / `posted_at` removed — approval and posting are the same event, recorded in `approved_by` / `approved_at`.

Vouchers created by the Accounts module (EP12) are written directly at `status='POSTED'` with `approved_by` / `approved_at` set from the AE user — because approval already happened in `acc_advance_requests`. No DRAFT or SUBMITTED intermediate state.

### Table: `acm_voucher_lines` (Transaction line items — for EP12+)
| Column | Type | Notes |
|--------|------|-------|
| id | Serial | PK |
| voucher_id | UUID | FK → acm_vouchers.id |
| gl_code | String(50) | FK → acm_accounts.code; CHECK referenced account is_postable=true |
| debit_amount | Numeric(15,2) | Default 0 |
| credit_amount | Numeric(15,2) | Default 0 (exactly one of debit/credit must be > 0 per line) |
| narration | Text | Line-level narration, nullable |
| cost_center | String(100) | Nullable |
| site | String(100) | Nullable |
| state | String(50) | Nullable |

Note: `entity_type`/`entity_id` removed from voucher_lines — entity is derivable from `gl_code` via `acm_accounts`. Single source of truth.

### Files to create
- `app/master/__init__.py`
- `app/master/accounts/__init__.py`
- `app/master/accounts/models.py` → `AcmAccount`, `AcmCodeSequence`
- `app/master/banks/__init__.py`
- `app/master/banks/models.py` → `AcmBank`
- `app/master/vouchers/__init__.py`
- `app/master/vouchers/models.py` → `AcmVoucher`, `AcmVoucherLine`
- `app/identity/__init__.py`
- `app/identity/models.py` → `User` (shared `users` table — see dedicated section below)
- `app/shared_logs/models.py` → `ApiLog` (shared `api_logs` table — see dedicated section below)
- `alembic/versions/0001_account_master_initial.py` (creates 6 tables + seeds 4 ROOTs + seeds the single admin user)

---

---

## Shared DB Tables (used by all backend apps)

These tables are **owned** by Account Master's alembic migrations (it's the first new app being built). Procurement and Accounts read/write them directly via SQLAlchemy models that mirror the same columns — but neither app's alembic creates or alters them (filtered out in their `env.py`).

### Table: `users` (auth only — no org hierarchy)
| Column | Type | Notes |
|--------|------|-------|
| user_id | String(20) | **PK** — context-dependent natural key: `VEN0001` (vendor), `EMP0001` (employee), `ADM0000001` (admin) |
| email | String(255) UNIQUE | login identifier |
| password_hash | String(255) | bcrypt |
| role | String(30) | ADMIN / MANAGER / VP_OPS / AE / EMPLOYEE / VENDOR |
| is_active | Bool | Default True |
| created_at / updated_at | DateTime(tz) | |

Dropped vs earlier draft: `full_name` (join from vendor/employee tables), `employee_id` (= user_id when prefix=EMP), `manager_user_id` / `department` (belong to org hierarchy — deferred).

Seed: one admin row `('ADM0000001', 'admin@smart.com', hash('admin'), 'ADMIN', true, ...)`.

### Table: `api_logs` (replaces `proc_api_logs`, `acm_api_logs`, `acc_api_logs`)
| Column | Type | Notes |
|--------|------|-------|
| id | BigSerial | PK |
| module | String(30) | PROCUREMENT / ACCOUNT_MASTER / ACCOUNTS |
| request_id | String(36) | UUID per request |
| timestamp | DateTime(tz) | |
| method | String(10) | GET/POST/… |
| path | String(500) | |
| status_code | Integer | |
| duration_ms | Integer | |
| user_id | String(20) | FK→users.user_id, nullable (unauthenticated calls) |
| ip_address | String(50) | |
| user_agent | String(500) | |
| request_body | JSONB | Nullable, truncated |
| response_body | JSONB | Nullable, truncated |
| error | Text | Nullable |

Indexes: `(module, timestamp DESC)`, `(user_id, timestamp DESC)`, `(path, status_code)`.

**Migration from procurement**: A data-migration step copies `proc_api_logs` rows into `api_logs` with `module='PROCUREMENT'`, then drops `proc_api_logs`. Commercial is untouched (their dev handles it separately).

---

## RBAC (Role-Based Access Control)

RBAC is implemented from day one on all new endpoints in Account Master and Accounts.

`app/auth/dependencies.py` adds:
```python
def require_role(*allowed_roles: str):
    def _guard(user: dict = Depends(get_current_user)):
        if user["role"] not in allowed_roles:
            raise HTTPException(403, detail={"message": "Insufficient role", "required": list(allowed_roles)})
        return user
    return _guard
```

Usage example:
```python
@router.post("/manager-approve")
async def manager_approve(..., user: dict = Depends(require_role("MANAGER", "ADMIN"))):
    ...
```

Role mapping for Accounts EP1-10:
| Endpoint | Required role |
|----------|---------------|
| Submit advance | EMPLOYEE, MANAGER, VP_OPS |
| My requests | EMPLOYEE, MANAGER, VP_OPS |
| Submit clarification | EMPLOYEE, MANAGER, VP_OPS |
| Manager approval list / approve / reject | MANAGER, ADMIN |
| VP approval list / approve / reject | VP_OPS, ADMIN |
| AE approval list | AE, ADMIN |

(Org-hierarchy filtering — "only show subordinates' requests to a specific manager" — is layered on later when the client data source is defined. For V1, any user with the role sees all pending requests at that tier.)

Procurement rework (separate follow-up batch): wire `require_role(...)` onto every existing procurement endpoint — single-admin credential stays functional but the infrastructure is ready for multi-role usage.

---

## Phase 2: Account Master COA APIs (5 endpoints — Batch 1)

**Goal**: Minimum APIs for Chart of Accounts management.

### Endpoints (first 5)
| # | Method | Path | Purpose |
|---|--------|------|---------|
| 1 | GET | /api/account-master/accounts/summary | Dashboard summary cards (counts by type, total balances) |
| 2 | GET | /api/account-master/accounts | List/search/filter accounts (lazy-load tree via `parentCode`) |
| 3 | GET | /api/account-master/accounts/types | Return supported types: ROOT, GROUP, LEDGER |
| 4 | GET | /api/account-master/accounts/generate-code | Preview next GL code for given `parentCode` |
| 5 | POST | /api/account-master/accounts | Create GROUP or LEDGER (auto-generates code) |

### Files
- `app/master/accounts/schemas.py` — Pydantic models (camelCase)
- `app/master/accounts/service.py` — Business logic
- `app/master/accounts/router.py` — Route handlers
- Update `app/main.py` — register router

### Key logic
- **List API**: Supports `parentCode` for lazy-load, `search` for text match, `type` filter, pagination
- **Balance computation**: SUM(voucher_lines debit - credit) for the account; for GROUPs sum recursively over descendant LEDGERs. No opening balances stored.
- **hasChildren**: computed per row via EXISTS subquery on parent_code
- **Create**: validate parent exists, name unique in parent, auto-generate GL code atomically using `acm_code_sequences` with `SELECT ... FOR UPDATE` to prevent race conditions
- **LEDGER + entity**: if request includes `entityType`/`entityId`, validate uniqueness via the partial unique constraint
- **Child suffix length**: depends on the NEW node's type — GROUP=2 digits, LEDGER=4 digits (see auto-gen algorithm above)

### Remaining COA endpoints (Batch 2, after Accounts EP1-10)
| # | Method | Path | Purpose |
|---|--------|------|---------|
| 6 | GET | /api/account-master/accounts/{id_or_code} | Get account details |
| 7 | PUT | /api/account-master/accounts/{id_or_code} | Rename account |
| 8 | DELETE | /api/account-master/accounts/{id_or_code} | Delete account (cascade) |

---

## Cross-App Communication (Accounts → Account Master)

The Accounts app (port 8003) does **not** call the Account Master app over HTTP. All 4 apps share the `smarterp` PostgreSQL database, so the Accounts app reads/writes `acm_*` tables directly via SQLAlchemy.

### How models are shared
Two options; we'll use **Option B** (duplicate model files):
- **A. Import from Account Master**: requires accounts/ to depend on accountMaster/ as a sibling package — fragile
- **B. Re-declare AcmAccount/AcmVoucher/AcmVoucherLine in `accounts/app/external/acm_models.py`** — same `__tablename__`, same columns, same `Base` metadata is NOT shared (each app has its own `Base`, but Alembic in Account Master owns the migrations)

**Rule**: Only the Account Master app's Alembic creates/alters `acm_*` tables. The Accounts app NEVER includes `acm_*` in its own migration autogenerate (filter them out in `alembic/env.py`).

### Example: looking up or creating an employee ledger (used by EP12)
```python
async def get_or_create_employee_ledger(db: AsyncSession, employee_id: str, employee_name: str) -> AcmAccount:
    # Look up existing ledger by entity
    result = await db.execute(
        select(AcmAccount).where(
            AcmAccount.entity_type == 'EMPLOYEE',
            AcmAccount.entity_id == employee_id,
        )
    )
    ledger = result.scalar_one_or_none()
    if ledger:
        return ledger

    # Auto-create under A0302 (Employee Advances GROUP)
    parent_code = 'A0302'
    new_code = await generate_next_code(db, parent_code, 'LEDGER')  # returns A03020001, A03020002, ...
    ledger = AcmAccount(
        code=new_code,
        name=f"Advance to {employee_name}",
        type='LEDGER',
        parent_code=parent_code,
        normal_balance='DR',
        entity_type='EMPLOYEE',
        entity_id=employee_id,
    )
    db.add(ledger)
    await db.flush()
    return ledger
```

### Example: posting a voucher from Accounts (EP12)
```python
# Look up the bank (and hence its GL code) from acm_banks
bank = await db.execute(select(AcmBank).where(AcmBank.bank_code == bank_code)).scalar_one()

voucher = AcmVoucher(
    voucher_no=generate_voucher_no('PAYMENT_VOUCHER'),
    voucher_type='PAYMENT_VOUCHER',
    transaction_date=date.today(),
    status='POSTED',           # approval = posting; created directly as POSTED
    total_debit=amount,
    total_credit=amount,
    source_module='ACCOUNTS',
    source_ref_id=request_id,  # ADV-202604-0001
    created_by=user.sub,
    approved_by=user.sub,      # AE who approved the advance
    approved_at=datetime.now(timezone.utc),
)
db.add(voucher)
await db.flush()

db.add_all([
    AcmVoucherLine(voucher_id=voucher.id, gl_code=employee_ledger.code,
                   debit_amount=amount, credit_amount=0,
                   narration=f"Advance to {employee_name}"),
    AcmVoucherLine(voucher_id=voucher.id, gl_code=bank.gl_code,
                   debit_amount=0, credit_amount=amount,
                   narration=f"Paid via {bank.bank_name}"),
])
```

---

## EP11/EP12 Inter-Dependency Map (For Reference — Not Implemented in This Batch)

EP1-10 don't touch Account Master. But the schema and patterns must support what's coming:

| Step | What Accounts module needs from Account Master |
|------|------------------------------------------------|
| **EP11 (AE list)** | None directly. Just shows VP-approved requests. |
| **EP12 (AE approve)** | (1) Validate `bankCode` exists in `acm_banks`. (2) Look up or auto-create employee LEDGER (via `entity_type='EMPLOYEE'`, `entity_id=employee_id`). (3) Insert balanced voucher as `status='POSTED'`: DR Employee LEDGER, CR Bank LEDGER. (4) Store `voucherNo` and `glCode` back on `acc_advance_requests`. |

This is why Phase 0-2 (Account Master skeleton + create LEDGER API + entity columns + voucher tables + banks table) must be done before EP12 — but NOT before EP1-10.

---

## Phase 3: Accounts Module App Skeleton

**Goal**: Bootable FastAPI app on port 8003.

### Directory structure
```
accounts/
├── run.py                              # Windows entry (port 8003)
├── requirements.txt
├── .env / .env.example
├── alembic.ini
├── alembic/
│   ├── env.py
│   └── versions/
├── app/
│   ├── __init__.py
│   ├── main.py                         # docs at /accounts/docs, health at /accounts/health
│   ├── config.py
│   ├── database.py
│   ├── auth/                           # Same as procurement
│   ├── logging/                        # writes to shared api_logs with module="ACCOUNTS"
│   ├── shared/                         # Same as procurement
│   └── accounts/
│       └── advance_requests/
│           ├── __init__.py
│           ├── models.py
│           ├── schemas.py
│           ├── service.py
│           └── router.py
```

---

## Phase 4: Accounts Module DB Table (Advance Requests)

### Table: `acc_advance_requests`
| Column | Type | Notes |
|--------|------|-------|
| request_id | String(30) | PK, format: ADV-YYYYMM-NNNN |
| employee_name | String(255) | Min 2 chars |
| employee_id | String(50) | Indexed |
| amount | Numeric(15,2) | > 0 |
| reason | JSONB | Array of strings |
| custom_reason | Text | Nullable, required if "Other" in reason |
| request_date | Date | |
| os_balance | Numeric(15,2) | Default 0, stored per-request |
| status | String(50) | Indexed. See status values below |
| remarks | Text | Rejection remarks, nullable |
| clarification | Text | Employee clarification, nullable |
| submitted_by | String(50) | |
| submitted_at | DateTime(tz) | |
| assigned_to | String(50) | Current approver, nullable |
| submitted_by_type | String(20) | "Employee" or "Manager" |
| manager_approved_by | String(50) | Nullable |
| manager_approved_at | DateTime(tz) | Nullable |
| vp_approved_by | String(50) | Nullable |
| vp_approved_at | DateTime(tz) | Nullable |
| vp_approved_before_deadline | Boolean | Nullable |
| processing_type | String(50) | Nullable |
| ae_approved_by | String(50) | Nullable |
| ae_approved_at | DateTime(tz) | Nullable |
| ae_approved_before_deadline | Boolean | Nullable |
| bank_id | String(50) | For EP12+, nullable |
| bank_code | String(50) | For EP12+, nullable |
| bank_name | String(255) | For EP12+, nullable |
| voucher_no | String(50) | For EP12+, nullable |
| transaction_id | String(50) | For EP12+, nullable |
| gl_code | String(50) | For EP12+, nullable |
| is_vp_request | Boolean | Default False |
| created_at | DateTime(tz) | |
| updated_at | DateTime(tz) | onupdate |

### Status Values
1. `Pending Manager Approval` — initial, or after clarification resubmit
2. `Rejected by Line Manager`
3. `Pending VP Approval`
4. `Rejected by VP Operations`
5. `Pending AE Approval`
6. `Approved`
7. `Rejected by AE`

### ID format
`ADV-YYYYMM-NNNN` — e.g., `ADV-202604-0001`
Generated by: query max request_id for current YYYYMM, extract NNNN, increment.

---

## Phase 5: First 5 Advance Request Endpoints (EP1-5)

| # | Method | Path | Description |
|---|--------|------|-------------|
| 1 | POST | /api/accounts/advance-requests | Submit advance request |
| 2 | GET | /api/accounts/advance-requests/my-requests | Fetch employee's requests |
| 3 | POST | /api/accounts/advance-requests/{requestId}/clarification | Submit clarification |
| 4 | GET | /api/accounts/advance-requests/manager-approval | Fetch for manager approval |
| 5 | POST | /api/accounts/advance-requests/{requestId}/manager-approve | Manager approve |

### EP1: Submit Advance Request
- Validate: `reason` must contain only valid options ("Visit to Client", "Travelling Allowance", "Petrol Expense", "Office Expense", "Other")
- If "Other" in reason, `customReason` is required (non-empty)
- `amount` must be > 0, `employeeName` min 2 chars
- Generate `ADV-YYYYMM-NNNN` request ID
- Set `os_balance = 0.0`, `status = "Pending Manager Approval"`, `submitted_by = employeeId`
- Response: 201 with requestId, status, assignedTo, submittedAt

### EP2: Fetch My Requests
- Query params: `employeeId` (required — since single auth, passed explicitly), `date`, `page`, `limit` (default 5)
- Filter by employee_id, optional date filter on request_date
- Paginate, return list

### EP3: Submit Clarification
- Validate: request exists, status is "Rejected by Line Manager" or "Rejected by VP Operations"
- `clarification` min 10 chars
- Set status → "Pending Manager Approval", store clarification text

### EP4: Fetch for Manager Approval
- Query params: `name`, `employeeId`, `date`, `requestId`, `page`, `limit`
- Filter: status = "Pending Manager Approval"
- Include `osBalance` from stored record
- Sort: pending first, then by submitted_at desc

### EP5: Manager Approve
- Validate: request exists, status = "Pending Manager Approval"
- Set status → "Pending VP Approval"
- Record `manager_approved_by` (from user.sub), `manager_approved_at` (now)

---

## Phase 6: Next 5 Advance Request Endpoints (EP6-10)

| # | Method | Path | Description |
|---|--------|------|-------------|
| 6 | POST | /api/accounts/advance-requests/{requestId}/manager-reject | Manager reject |
| 7 | GET | /api/accounts/advance-requests/vp-approval | Fetch for VP approval |
| 8 | POST | /api/accounts/advance-requests/{requestId}/vp-approve | VP approve (deadline) |
| 9 | POST | /api/accounts/advance-requests/{requestId}/vp-reject | VP reject |
| 10 | GET | /api/accounts/advance-requests/ae-approval | Fetch for AE approval |

### EP6: Manager Reject
- `remarks` min 10 chars
- Set status → "Rejected by Line Manager"

### EP7: VP Approval List
- Same filter params as EP4
- Include `submittedByType`, `osBalance`
- **Deadline logic**: compute IST time, check if before 11:59 AM
- Return `currentTime`, `isBeforeDeadline`, `deadline: "11:59"` alongside requests

### EP8: VP Approve (Critical Deadline Logic)
- Check server time in IST (Asia/Kolkata)
- Before 11:59 AM IST → `vpApprovedBeforeDeadline = true`, `processingType = "Same day processing eligible"`
- After 11:59 AM IST → `vpApprovedBeforeDeadline = false`, `processingType = "Next working day processing"`
- Set status → "Pending AE Approval"
```python
from zoneinfo import ZoneInfo
IST = ZoneInfo("Asia/Kolkata")
DEADLINE = time(11, 59)
is_before = datetime.now(IST).time() < DEADLINE
```

### EP9: VP Reject
- `remarks` min 15 chars (higher than manager's 10)
- Set status → "Rejected by VP Operations"

### EP10: AE Approval List
- Filter params: `name`, `empId` (note: spec uses `empId` not `employeeId`), `date`, `requestId`, `page`, `limit`
- Include VP metadata: `vpApprovedAt`, `vpApprovedBy`, `vpApprovedBeforeDeadline`, `isVPRequest`
- Same deadline computation as EP7

---

## Verification Plan

### After Phase 0-1 (Account Master skeleton + tables)
1. Create `.venv`, install deps, run `alembic upgrade head`
2. Verify 4 ROOT accounts (A, L, R, X) seeded by migration
3. Start app: `python run.py 8002` → confirm `/account-master/health` returns OK
4. Login at `/account-master/docs` → get JWT

### After Phase 2 (COA APIs)
5. Test 5 COA endpoints via Postman
6. Create test hierarchy via API: GROUP `A01` (Current Assets) → GROUP `A0102` (Bank Accounts) → LEDGER `A010201` (HDFC Bank)
7. Create entity-container GROUP `A03` → `A0302` (Employee Advances) with `isEntityContainer=true`; verify next code preview returns `A03020001` (4-digit suffix)
8. Verify lazy-load tree expansion (get ROOTs → expand A → expand A01 → expand A0102)

### After Phase 3-4 (Accounts skeleton + table)
8. Create `.venv`, install deps, run `alembic upgrade head`
9. Start app: `python run.py 8003` → confirm `/accounts/health` returns OK

### After Phase 5 (EP1-5)
10. EP1: Submit 3 advance requests (different reasons, one with "Other")
11. EP2: Fetch my-requests for the employeeId
12. EP5: Manager-approve one request → verify status change
13. EP6: Manager-reject another → verify status change
14. EP3: Submit clarification → verify status resets to "Pending Manager Approval"
15. EP4: Verify manager-approval list shows pending requests with correct sort

### After Phase 6 (EP6-10)
16. EP8: VP-approve (test deadline flag)
17. EP9: VP-reject one
18. EP10: Verify AE-approval list shows VP-approved requests with metadata

---

## Critical Patterns (from Procurement)

| Pattern | What to replicate |
|---------|-------------------|
| Event loop | `WindowsSelectorEventLoopPolicy()` in `run.py` + top of `main.py` |
| DB setup | `create_async_engine`, `async_sessionmaker`, `get_db()` yield |
| Auth | HTTPBearer, `get_current_user`, single admin credential |
| Response wrapper | `success_response()` → `ApiResponse` with `responseId`, `timestamp`, `results` |
| Pagination | `paginate(query, db, page, limit)` → `(items, meta_dict)` |
| Exception handlers | HTTP, IntegrityError, RequestValidationError handlers |
| Models | `Mapped[]` + `mapped_column()`, `DateTime(timezone=True)`, lambda defaults |
| Schemas | Pydantic v2, camelCase, `from_attributes`, `from_orm()` classmethod |
| Service | Async, `db: AsyncSession` first param, `HTTPException` for errors |
| Validation | `Field(..., min_length=N)` for required strings, `Field(..., gt=0)` for numbers |
| Error format | `HTTPException(detail={"message": "...", "extra": "..."})` |

---

## Key Files to Reference During Implementation

- `procurement/app/main.py` — router registration, exception handlers
- `procurement/app/database.py` — DB setup pattern
- `procurement/app/config.py` — settings pattern
- `procurement/app/auth/dependencies.py` — JWT handling
- `procurement/app/shared/schemas.py` — ApiResponse, success_response()
- `procurement/app/shared/pagination.py` — paginate() helper
- `procurement/app/logging/middleware.py` — request logging
- `procurement/app/procurement/vendors/` — complete module example (models/schemas/service/router)
- `procurement/run.py` — Windows startup
- `procurement/alembic/env.py` — async migration setup
- `procurement/.env` — env vars (same DB URL, JWT secret)
- `accountMaster/Accounts Master API + PRD.md` — Account Master spec (sections 1-10 for COA)
- `accounts/API SPECIFICATION Accounts Module.md` — Accounts spec (section 1, EP1-10)
