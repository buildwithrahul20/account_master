"""
generate_postman.py
-------------------
Generates SmartERP-AccountMaster.postman_collection.json from code.
Run:  python generate_postman.py
Output: SmartERP-AccountMaster.postman_collection.json (overwrites existing)
"""

import json
import uuid

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

COLLECTION_NAME = "SmartERP - Account Master"
BASE_URL_VAR = "{{base_url}}"
AUTH_HEADER = [{"key": "Authorization", "value": "Bearer {{token}}"}]
JSON_HEADER = [{"key": "Content-Type", "value": "application/json"}]

COLLECTION_VARIABLES = [
    {"key": "base_url", "value": "https://dev-int.ismart.org/legacy"},
    {"key": "token", "value": ""},
    {"key": "email", "value": "am@erp.local"},
    {"key": "password", "value": "Test@123"},
    {"key": "lastAccountId", "value": ""},
    {"key": "lastAccountCode", "value": ""},
    {"key": "lastParentCode", "value": "A"},
    {"key": "fixedAssetGl", "value": "A1001"},
    {"key": "employeeGl", "value": "A3001001001-EMP-006"},
    {"key": "bankGl", "value": "A3004001001"},
    {"key": "tdsReceivableGl", "value": "A3006001"},
    {"key": "prepaidGl", "value": "A3005001"},
    {"key": "clientCode", "value": "SL-CLI-001"},
    {"key": "gstInputGl", "value": "A3007001001"},
    {"key": "conveyanceGl", "value": "L2001001"},
    {"key": "salaryLiabGl", "value": "L2002001"},
    {"key": "tdsPayableGl", "value": "L2003001"},
    {"key": "relieverGl", "value": "L2001002"},
    {"key": "vendorCode", "value": "L2005_001"},
    {"key": "gstPayableGl", "value": "L3001"},
    {"key": "revenueGl", "value": "R1001001"},
    {"key": "internalExpGl", "value": "X1001002001"},
    {"key": "fixedAssetEntryId", "value": ""},
    {"key": "employeeId", "value": ""},
]

# ---------------------------------------------------------------------------
# Helper builders
# ---------------------------------------------------------------------------

def _uid():
    return str(uuid.uuid4())


def url(raw_path: str, query_params: list[tuple] | None = None) -> dict:
    """
    Build a Postman URL object.
    query_params: list of (key, value, description) tuples — all optional values
                  use empty string "" to leave them blank in the collection.
    """
    full_raw = f"{BASE_URL_VAR}{raw_path}"
    enabled = [(k, v) for k, v, _ in (query_params or []) if v != ""]
    if enabled:
        full_raw += "?" + "&".join(f"{k}={v}" for k, v in enabled)
    clean = raw_path.split("?")[0]
    segments = [s for s in clean.lstrip("/").split("/") if s]
    obj: dict = {"raw": full_raw, "host": ["{{base_url}}"], "path": segments}
    if query_params:
        # Blank optional params stay listed (so the request documents them) but are
        # disabled: sending an empty value such as ?fromDate= fails validation (422).
        obj["query"] = [
            {"key": k, "value": v, "description": d, **({"disabled": True} if v == "" else {})}
            for k, v, d in query_params
        ]
    return obj


def auth_header_only() -> list:
    return list(AUTH_HEADER)


def json_headers() -> list:
    return list(JSON_HEADER)


def auth_and_json_headers() -> list:
    return AUTH_HEADER + JSON_HEADER


def test_script(*lines: str) -> list:
    base = [
        'pm.test("Status 200", () => pm.response.to.have.status(200));',
        'pm.test("Has results", () => pm.expect(pm.response.json()).to.have.property("results"));',
    ]
    return [{"listen": "test", "script": {"type": "text/javascript", "exec": base + list(lines)}}]


def save_var_script(var_key: str, data_path: str = "id", extra: list | None = None) -> list:
    """Auto-save a field from res.results into a collection variable."""
    lines = [
        "const res = pm.response.json();",
        "if (res && res.results !== undefined) {",
        f'    const val = (res.results["{data_path}"] !== undefined) ? res.results["{data_path}"] : res.results;',
        "    if (val !== null && val !== undefined) {",
        f'        pm.collectionVariables.set("{var_key}", String(val));',
        f'        console.log("{var_key} =", String(val));',
        "    }",
        "}",
        'pm.test("Status 200", () => pm.response.to.have.status(200));',
        'pm.test("Has results", () => pm.expect(pm.response.json()).to.have.property("results"));',
    ]
    if extra:
        lines += extra
    return [{"listen": "test", "script": {"type": "text/javascript", "exec": lines}}]


def item(name: str, method: str, path: str | dict, headers: list, body=None,
         desc: str = "", events: list | None = None,
         query_params: list[tuple] | None = None) -> dict:
    """Build a single Postman request item."""
    request: dict = {
        "method": method,
        "url": path if isinstance(path, dict) else url(path, query_params),
        "header": headers,
    }
    if desc:
        request["description"] = desc
    if body:
        request["body"] = body
    obj: dict = {"name": name, "request": request}
    if events:
        obj["event"] = events
    return obj


def raw_body(payload: dict) -> dict:
    return {"mode": "raw", "raw": json.dumps(payload, indent=2), "options": {"raw": {"language": "json"}}}


def folder(name: str, items: list, desc: str = "") -> dict:
    f: dict = {"name": name, "item": items}
    if desc:
        f["description"] = desc
    return f


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------

def health_folder() -> dict:
    return folder("Health", [
        item(
            "Health Check",
            "GET",
            "/account-master/health",
            headers=[],
            desc="Liveness probe. No auth required.",
            events=[{"listen": "test", "script": {"type": "text/javascript", "exec": [
                'pm.test("Status 200", () => pm.response.to.have.status(200));',
                'pm.test("Healthy", () => pm.expect(pm.response.json().status).to.eql("healthy"));',
            ]}}],
        )
    ])


def auth_folder() -> dict:
    login_save = [
        "const j = pm.response.json();",
        "if (j && j.results && j.results.access_token) {",
        "    pm.collectionVariables.set('token', j.results.access_token);",
        "    console.log('token saved');",
        "}",
        'pm.test("Status 200", () => pm.response.to.have.status(200));',
    ]
    return folder("Auth", [
        item(
            "Login",
            "POST",
            "/api/v1/account-master/auth/login",
            headers=json_headers(),
            body=raw_body({"email": "{{email}}", "password": "{{password}}"}),
            desc="Logs in and auto-saves JWT to {{token}}.",
            events=[{"listen": "test", "script": {"type": "text/javascript", "exec": login_save}}],
        )
    ])


def accounts_folder() -> dict:
    """Chart of Accounts — 7 endpoints."""

    save_code_and_id = [
        "const res = pm.response.json();",
        "if (res && res.results) {",
        '    pm.collectionVariables.set("lastAccountId",   String(res.results.id   ?? ""));',
        '    pm.collectionVariables.set("lastAccountCode", String(res.results.code ?? ""));',
        '    console.log("account id =", res.results.id, " code =", res.results.code);',
        "}",
        'pm.test("Status 200/201", () => pm.expect(pm.response.code).to.be.oneOf([200, 201]));',
        'pm.test("Has results", () => pm.expect(pm.response.json()).to.have.property("results"));',
    ]

    return folder("Chart of Accounts", [
        item(
            "EP1 — Summary",
            "GET",
            "/api/v1/account-master/accounts/summary",
            headers=auth_header_only(),
            desc="Dashboard counts: total, by type, active/inactive split.",
            events=test_script(),
        ),
        item(
            "EP2 — Account Types",
            "GET",
            "/api/v1/account-master/accounts/types",
            headers=auth_header_only(),
            desc="Returns allowed account types with labels and postable flag.",
            events=test_script(),
        ),
        item(
            "EP3 — Generate Code",
            "GET",
            "/api/v1/account-master/accounts/generate-code",
            headers=auth_header_only(),
            query_params=[
                ("parentCode", "{{lastParentCode}}", "Parent GL code (e.g. A, L, A1001)"),
                ("type", "ACCOUNT", "FOLDER | SUBFOLDER | SUB_SUBFOLDER | ACCOUNT"),
            ],
            desc="Preview the next available GL code under a parent.",
            events=test_script(),
        ),
        item(
            "EP4 — List Accounts",
            "GET",
            "/api/v1/account-master/accounts",
            headers=auth_header_only(),
            query_params=[
                ("page",            "1",      "Page number (1-based)"),
                ("limit",           "20",     "Items per page"),
                ("parentCode",      "",       "Filter by parent GL code"),
                ("type",            "",       "FOLDER | SUBFOLDER | SUB_SUBFOLDER | ACCOUNT"),
                ("targetType",      "",       "Alias filter for UI dropdowns"),
                ("isPostable",      "",       "true | false"),
                ("search",          "",       "Search by name or code"),
                ("includeInactive", "false",  "Include soft-deleted accounts"),
                ("sortBy",          "code",   "Field to sort by"),
                ("sortOrder",       "asc",    "asc | desc"),
            ],
            desc="Paginated account list with optional filters.",
            events=test_script(),
        ),
        item(
            "EP5 — Create Account",
            "POST",
            "/api/v1/account-master/accounts",
            headers=auth_and_json_headers(),
            body=raw_body({"name": "Postman Test Account {{$timestamp}}", "parentCode": "{{lastParentCode}}", "type": "ACCOUNT"}),
            desc="Creates a new GL account under parentCode. Auto-saves id → {{lastAccountId}} and code → {{lastAccountCode}}.",
            events=[{"listen": "test", "script": {"type": "text/javascript", "exec": save_code_and_id}}],
        ),
        item(
            "EP6 — Update Account",
            "PUT",
            "/api/v1/account-master/accounts/{{lastAccountId}}",
            headers=auth_and_json_headers(),
            body=raw_body({"name": "Postman Updated Account {{$timestamp}}"}),
            desc="Rename or reparent an account by its numeric id.",
            events=test_script(),
        ),
        item(
            "EP7 — Delete Account",
            "DELETE",
            "/api/v1/account-master/accounts/{{lastAccountId}}",
            headers=auth_header_only(),
            desc="Soft-delete (deactivate) an account. Fails if it has children or journal entries.",
            events=test_script(),
        ),
    ], desc="CRUD operations for the Chart of Accounts hierarchy (GL codes).")


# ---------------------------------------------------------------------------
# Ledger sub-folders
# ---------------------------------------------------------------------------

def _ledger_trio(label: str, base_path: str,
                 gl_var: str,
                 entries_params: list[tuple] | None = None) -> list:
    """
    Returns [header, entries, footer] items for a standard ledger trio.
    base_path  : e.g.  /api/v1/account-master/ledger/bank/{gl_var}
    entries_params: additional query params beyond page/limit.
    """
    default_q = [
        ("page",  "1",  "Page number"),
        ("limit", "20", "Items per page"),
    ]
    eq = default_q + (entries_params or [])

    # Replace {gl_var} placeholder with actual variable reference
    header_path   = base_path + "/header"
    entries_path  = base_path + "/entries"
    footer_path   = base_path + "/footer"

    return [
        item(f"{label} — Header",  "GET", header_path,  auth_header_only(), events=test_script()),
        item(f"{label} — Entries", "GET", entries_path, auth_header_only(), query_params=eq, events=test_script()),
        item(f"{label} — Footer",  "GET", footer_path,  auth_header_only(), events=test_script()),
    ]


def ledger_folder() -> dict:
    """All specialized ledger endpoints under /api/v1/account-master/ledger."""

    BASE = "/api/v1/account-master/ledger"

    sections = []

    # -- Fixed Assets --------------------------------------------------------
    fa_base = f"{BASE}/fixed-assets/{{{{fixedAssetGl}}}}"
    sections.append(folder("Fixed Assets", [
        item("Fixed Assets — Summary", "GET", f"{fa_base}/summary",
             auth_header_only(),
             query_params=[
                 ("asOfDate",        "", "ISO date (YYYY-MM-DD) — defaults to today"),
                 ("includeDisposed", "false", "Include disposed assets"),
             ],
             events=test_script()),
        item("Fixed Assets — Entries", "GET", f"{fa_base}/entries",
             auth_header_only(),
             query_params=[
                 ("page",            "1",  ""),
                 ("limit",           "20", ""),
                 ("fromDate",        "",   "ISO date"),
                 ("toDate",          "",   "ISO date"),
                 ("asOfDate",        "",   "ISO date"),
                 ("entryType",       "",   "PURCHASE | DEPRECIATION | DISPOSAL | ADJUSTMENT"),
                 ("assetStatus",     "",   "ACTIVE | DISPOSED | UNDER_MAINTENANCE"),
                 ("assetTag",        "",   "Asset tag filter"),
                 ("sortBy",          "date", ""),
                 ("sortOrder",       "desc", "asc | desc"),
                 ("includeReversed", "false", ""),
             ],
             events=test_script(
                 "const fa = (pm.response.json().results || {}).entries || [];",
                 "if (fa.length) { pm.collectionVariables.set('fixedAssetEntryId', fa[0].entryId); }")),
        item("Fixed Assets — Entry Details", "GET",
             f"{BASE}/fixed-assets/entries/{{{{fixedAssetEntryId}}}}/details",
             auth_header_only(),
             desc="Full detail for a single fixed-asset journal entry.",
             events=test_script()),
    ]))

    # -- Employee Advances ----------------------------------------------------
    ea_base = f"{BASE}/employee-advances/{{{{employeeGl}}}}"
    sections.append(folder("Employee Advances", [
        item("Employee Advances — List (saves employeeGl)", "GET", f"{BASE}/employee-advances",
             auth_header_only(),
             query_params=[("search", "", "Employee name or id")],
             desc="Lists every employee advance ledger. The per-employee requests below take one of these "
                  "glCode values (A3001001001-EMP-<n>), not an X... expense code.",
             events=[{"listen": "test", "script": {"type": "text/javascript", "exec": [
                 "const res = pm.response.json();",
                 "const first = res && res.results && (res.results.items || [])[0];",
                 "if (first && first.glCode) { pm.collectionVariables.set('employeeGl', first.glCode); }",
                 'pm.test("Status 200", () => pm.response.to.have.status(200));',
                 'pm.test("Has items", () => pm.expect(res.results.items).to.be.an("array"));',
             ]}}]),
        item("Employee Advances — Validate Settlement", "GET",
             f"{ea_base}/validate-settlement",
             auth_header_only(),
             query_params=[("creditAmount", "1", "Credit amount to validate (must be > 0)")],
             events=test_script()),
        *_ledger_trio("Employee Advances", ea_base, "employeeGl", [
            ("fromDate",  "", "ISO date"),
            ("toDate",    "", "ISO date"),
            ("entryType", "", "ADVANCE | SETTLEMENT | ADJUSTMENT"),
            ("status",    "", "OPEN | PARTIALLY_SETTLED | SETTLED"),
        ])[1:],  # header + entries + footer but skip header duplicate
        item("Employee Advances — Header", "GET", f"{ea_base}/header",
             auth_header_only(), events=test_script()),
    ]))

    # -- Reliever Expense ----------------------------------------------------
    rel_base = f"{BASE}/expense/reliever"
    sections.append(folder("Reliever Expense (X1001001003)", [
        item("Reliever — Header", "GET", f"{rel_base}/header", auth_header_only(), events=test_script()),
        item("Reliever — Entries", "GET", f"{rel_base}/entries", auth_header_only(),
             query_params=[
                 ("page",     "1",  ""),
                 ("limit",    "20", ""),
                 ("fromDate", "",   "ISO date"),
                 ("toDate",   "",   "ISO date"),
                 ("search",   "",   "Search term"),
             ], events=test_script()),
        item("Reliever — Footer", "GET", f"{rel_base}/footer", auth_header_only(), events=test_script()),
    ]))

    # -- Bank Ledger ---------------------------------------------------------
    bank_base = f"{BASE}/bank/{{{{bankGl}}}}"
    sections.append(folder("Bank Ledger (A3004xxx)", _ledger_trio(
        "Bank", bank_base, "bankGl",
        [("fromDate", "", "ISO date"), ("toDate", "", "ISO date"),
         ("status", "", "CLEARED | UNCLEARED | BOUNCED")]
    )))

    # -- TDS Receivable ------------------------------------------------------
    tds_r_base = f"{BASE}/tds-receivable/{{{{tdsReceivableGl}}}}"
    sections.append(folder("TDS Receivable (A3006xxx)", _ledger_trio(
        "TDS Receivable", tds_r_base, "tdsReceivableGl",
        [("fromDate", "", "ISO date"), ("toDate", "", "ISO date"),
         ("quarter", "", "Q1 | Q2 | Q3 | Q4")]
    )))

    # -- Prepaid Expense -----------------------------------------------------
    pre_base = f"{BASE}/prepaid/{{{{prepaidGl}}}}"
    sections.append(folder("Prepaid Expense (A3002xxx)", [
        item("Prepaid — Validate Amortization", "GET",
             f"{pre_base}/validate-amortization",
             auth_header_only(),
             query_params=[
                 ("creditAmount", "1", "Amount to amortize (> 0)"),
                 ("jvDate", "", "Journal voucher date (ISO)"),
             ], events=test_script()),
        item("Prepaid — Entries", "GET", f"{pre_base}/entries", auth_header_only(),
             query_params=[
                 ("page",        "1",  ""),
                 ("limit",       "20", ""),
                 ("fromDate",    "",   "ISO date"),
                 ("toDate",      "",   "ISO date"),
                 ("voucherType", "",   "Voucher type filter"),
                 ("vendor",      "",   "Vendor name filter"),
             ], events=test_script()),
        item("Prepaid — Footer", "GET", f"{pre_base}/footer", auth_header_only(), events=test_script()),
    ]))

    # -- Sundry Debtors (Client AR) ------------------------------------------
    sd_base = f"{BASE}/sundry-debtors/{{{{clientCode}}}}"
    sections.append(folder("Sundry Debtors / Client AR (A3003xxx)", _ledger_trio(
        "Sundry Debtors", sd_base, "clientCode",
        [("fromDate", "", "ISO date"), ("toDate", "", "ISO date"),
         ("entryType", "", "INVOICE | RECEIPT | CREDIT_NOTE"),
         ("searchTerm", "", "Search by invoice no or narration")]
    )))

    # -- GST Input -----------------------------------------------------------
    gst_in_base = f"{BASE}/gst-input/{{{{gstInputGl}}}}"
    sections.append(folder("GST Input (A3007xxx)", _ledger_trio(
        "GST Input", gst_in_base, "gstInputGl",
        [("fromDate", "", "ISO date"), ("toDate", "", "ISO date"),
         ("status", "", "CLAIMABLE | CLAIMED | INELIGIBLE"),
         ("searchTerm", "", "Search term")]
    )))

    # -- Conveyance Payable --------------------------------------------------
    conv_base = f"{BASE}/conveyance-payable/{{{{conveyanceGl}}}}"
    sections.append(folder("Conveyance Payable (L2001001)", _ledger_trio(
        "Conveyance Payable", conv_base, "conveyanceGl",
        [("fromDate", "", "ISO date"), ("toDate", "", "ISO date"),
         ("entryType", "", "ACCRUAL | PAYMENT"),
         ("status", "", "PENDING | PAID")]
    )))

    # -- Salary & Compliance Liability ---------------------------------------
    sal_base = f"{BASE}/salary-liability/{{{{salaryLiabGl}}}}"
    sections.append(folder("Salary & Compliance Liability (L2002xxx)", _ledger_trio(
        "Salary Liability", sal_base, "salaryLiabGl",
        [("fromDate", "", "ISO date"), ("toDate", "", "ISO date"),
         ("batchSearch", "", "Payroll batch ID or month")]
    )))

    # -- TDS Payable ---------------------------------------------------------
    tds_p_base = f"{BASE}/tds-payable/{{{{tdsPayableGl}}}}"
    sections.append(folder("TDS Payable (L2003xxx)", _ledger_trio(
        "TDS Payable", tds_p_base, "tdsPayableGl",
        [("search", "", "Search by deductee or challan no")]
    )))

    # -- Employee Reliever ---------------------------------------------------
    rel_l_base = f"{BASE}/employee-reliever/{{{{relieverGl}}}}"
    sections.append(folder("Employee Reliever Payable (L2001002)", _ledger_trio(
        "Employee Reliever", rel_l_base, "relieverGl",
        [("fromDate", "", "ISO date"), ("toDate", "", "ISO date"),
         ("entryType", "", "ACCRUAL | PAYMENT"),
         ("status", "", "PENDING | PAID")]
    )))

    # -- Vendor Ledger -------------------------------------------------------
    ven_base = f"{BASE}/vendor/{{{{vendorCode}}}}"
    sections.append(folder("Vendor Ledger (L2005)", _ledger_trio(
        "Vendor", ven_base, "vendorCode",
        [("fromDate",     "", "ISO date"),
         ("toDate",       "", "ISO date"),
         ("search",       "", "Search term"),
         ("entryType",    "", "BILL | PAYMENT | DEBIT_NOTE | CREDIT_NOTE"),
         ("statusFilter", "", "OPEN | PARTIAL | PAID | OVERDUE"),
         ("category",     "", "GL prefix category filter")]
    )))

    # -- Statutory GST Payable -----------------------------------------------
    gst_p_base = f"{BASE}/statutory-liability/{{{{gstPayableGl}}}}"
    sections.append(folder("Statutory GST Payable (L3000 series)", _ledger_trio(
        "Statutory GST", gst_p_base, "gstPayableGl",
        [("search", "", "Search by GSTIN or period")]
    )))

    # -- Revenue -------------------------------------------------------------
    rev_base = f"{BASE}/revenue/{{{{revenueGl}}}}"
    sections.append(folder("Revenue / Direct Income (R1001xxx)", _ledger_trio(
        "Revenue", rev_base, "revenueGl",
        [("fromDate",  "", "ISO date"),
         ("toDate",    "", "ISO date"),
         ("entryType", "", "INVOICE | CREDIT_NOTE | RECEIPT"),
         ("search",    "", "Search term")]
    )))

    # -- Internal Expense ----------------------------------------------------
    int_base = f"{BASE}/expense/internal/{{{{internalExpGl}}}}"
    sections.append(folder("Internal Expense (Travel/Hotel/Parking/Food)", _ledger_trio(
        "Internal Expense", int_base, "internalExpGl",
        [("fromDate",    "", "ISO date"),
         ("toDate",      "", "ISO date"),
         ("search",      "", "Employee name or voucher no"),
         ("costCenter",  "", "Cost center code")]
    )))

    # -- HK Materials --------------------------------------------------------
    hk_base = f"{BASE}/expense/hk-materials"
    sections.append(folder("HK Materials Expense (X1001004001)", [
        item("HK Materials — Header", "GET", f"{hk_base}/header",
             auth_header_only(), events=test_script()),
        item("HK Materials — Entries", "GET", f"{hk_base}/entries",
             auth_header_only(),
             query_params=[
                 ("page",       "1",  ""),
                 ("limit",      "20", ""),
                 ("fromDate",   "",   "ISO date"),
                 ("toDate",     "",   "ISO date"),
                 ("search",     "",   "Search term"),
                 ("entryType",  "",   "PO | GRN | PAYMENT"),
                 ("vendorName", "",   "Vendor name filter"),
             ], events=test_script()),
    ]))

    # -- Salary & Wages ------------------------------------------------------
    sw_base = f"{BASE}/expense/salary-wages"
    sections.append(folder("Salary & Wages Expense (X2001001001)", [
        item("Salary & Wages — Header", "GET", f"{sw_base}/header",
             auth_header_only(), events=test_script()),
        item("Salary & Wages — Entries", "GET", f"{sw_base}/entries",
             auth_header_only(),
             query_params=[
                 ("page",        "1",  ""),
                 ("limit",       "20", ""),
                 ("department",  "",   "Department code"),
                 ("costCenter",  "",   "Cost center code"),
                 ("startDate",   "",   "ISO date"),
                 ("endDate",     "",   "ISO date"),
             ], events=test_script()),
        item("Salary & Wages — Footer", "GET", f"{sw_base}/footer",
             auth_header_only(), events=test_script()),
    ]))

    # -- Conveyance Expense (EP 21) -----------------------------------------
    cx_base = f"{BASE}/expense/conveyance"
    sections.append(folder("Conveyance Expense (X2001003) — EP 21", [
        item("Conveyance Expense — Header", "GET", f"{cx_base}/header",
             auth_header_only(), events=test_script(
                 'pm.test("GL is X2001003", () => pm.expect(pm.response.json().results.glCode).to.eql("X2001003"));')),
        item("Conveyance Expense — Entries", "GET", f"{cx_base}/entries",
             auth_header_only(),
             query_params=[
                 ("page",         "1",  ""),
                 ("limit",        "50", "Max 200"),
                 ("fromDate",     "",   "ISO date"),
                 ("toDate",       "",   "ISO date"),
                 ("entryType",    "",   "Entry type filter"),
                 ("costCenter",   "",   "Cost center code"),
                 ("employee",     "",   "Employee ID or name"),
                 ("statusFilter", "",   "Status filter"),
             ], events=test_script()),
        item("Conveyance Expense — Footer", "GET", f"{cx_base}/footer",
             auth_header_only(), events=test_script()),
        item("Conveyance Expense — Header via /expense/internal/X2001003", "GET",
             f"{BASE}/expense/internal/X2001003/header", auth_header_only(),
             desc="Same data as the EP 21 header; kept for screens that call the internal-expense URL.",
             events=test_script(
                 'pm.test("GL is X2001003", () => pm.expect(pm.response.json().results.glCode).to.eql("X2001003"));')),
    ], "Branch Conveyance Expense ledger (EP 21)."))

    return folder(
        "Ledger Views",
        sections,
        desc="Read-only specialized ledger endpoints. Set the appropriate GL code variable before running."
    )


# ---------------------------------------------------------------------------
# Assemble & write
# ---------------------------------------------------------------------------

def employees_folder() -> dict:
    """Employees CRUD on a throwaway employee: create -> list -> get -> update -> delete.

    DELETE /employees (no id) deletes every employee and is deliberately not included.
    """
    emp_base = "/api/v1/account-master/employees"
    save_id = [
        "const res = pm.response.json();",
        "if (res && res.results && res.results.id) { pm.collectionVariables.set('employeeId', String(res.results.id)); }",
        'pm.test("Status 200/201", () => pm.expect(pm.response.code).to.be.oneOf([200, 201]));',
        'pm.test("Has results", () => pm.expect(res).to.have.property("results"));',
    ]
    return folder("Employees", [
        item("Create Employee (throwaway)", "POST", emp_base, auth_and_json_headers(),
             body=raw_body({
                 "first_name": "Postman", "last_name": "Check",
                 "email": "postman.check.{{$timestamp}}@example.com",
                 "joining_date": "2026-01-01", "password": "Test@123", "region": "NORTH",
                 "designation": "Operation Executive", "department": "Operations",
                 "employment_type": "FULL_TIME", "basic_salary": 20000,
             }),
             events=[{"listen": "test", "script": {"type": "text/javascript", "exec": save_id}}]),
        item("List Employees", "GET", emp_base, auth_header_only(),
             query_params=[("page", "1", ""), ("limit", "20", ""), ("search", "Postman", "Name/email search"),
                           ("department", "", ""), ("employmentType", "", "FULL_TIME | PART_TIME | CONTRACT | INTERN"),
                           ("includeInactive", "false", "")],
             events=test_script()),
        item("Get Employee", "GET", f"{emp_base}/{{{{employeeId}}}}", auth_header_only(), events=test_script()),
        item("Update Employee", "PUT", f"{emp_base}/{{{{employeeId}}}}", auth_and_json_headers(),
             body=raw_body({"department": "Postman QA", "phone": "9000000000"}), events=test_script()),
        item("Delete Employee (deactivates)", "DELETE", f"{emp_base}/{{{{employeeId}}}}", auth_header_only(),
             events=test_script()),
    ], "Runs against a throwaway employee it creates, then deactivates it. "
       "DELETE /employees (all employees, org:admin) is intentionally left out.")


def build_collection() -> dict:
    return {
        "info": {
            "_postman_id": "smarterp-account-master",
            "name": COLLECTION_NAME,
            "description": "SmartERP Account Master API (port 8002).\n\nQuick start:\n  1. python run.py 8002\n  2. Run [Auth > Login] — JWT is auto-saved to {{token}}\n  3. Set GL code variables (fixedAssetGl, bankGl, …) to real codes from your DB\n  4. Run any ledger trio: Header → Entries → Footer\n\nBase URL: {{base_url}}\nSchema: https://schema.getpostman.com/json/collection/v2.1.0/collection.json\n\nLogin: only employees with designation 'Account Manager' can log in (e.g. am@erp.local / Test@123). Other roles such as OE get 403 'Access restricted to Account Managers only' by design.\nAll API routes are under /api/v1/account-master/*.\n\nSelect the 'Dev' environment (SmartERP-AccountMaster.Dev.postman_environment.json) for the dev server; for a local run set base_url to http://localhost:8002.\n\nEP 21 (Branch Conveyance Expense, X2001003): /ledger/expense/conveyance/header|entries|footer. /ledger/expense/internal/X2001003/* returns the same data.\nEmployee advance ledgers take A3001001001-EMP-<n> codes: get them from GET /ledger/employee-advances.\nNot included on purpose: DELETE /employees (deletes every employee, org:admin only).",
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "variable": COLLECTION_VARIABLES,
        "item": [
            health_folder(),
            auth_folder(),
            accounts_folder(),
            employees_folder(),
            ledger_folder(),
        ],
    }


def main():
    output_path = "SmartERP-AccountMaster.postman_collection.json"
    collection = build_collection()
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(collection, f, indent=2, ensure_ascii=False)

    # Quick stats
    def count_requests(items):
        total = 0
        for it in items:
            if "item" in it:
                total += count_requests(it["item"])
            elif "request" in it:
                total += 1
        return total

    n = count_requests(collection["item"])
    print(f"Generated: {output_path}")
    print(f"Total requests: {n}")
    print(f"Collection variables: {len(COLLECTION_VARIABLES)}")


if __name__ == "__main__":
    main()
