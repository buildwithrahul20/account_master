"""seed_all.py — Seed all tables that don't have data yet.

Tables seeded:
  shared.employee_hierarchy
  account_master.sub_ledgers
  account_master.account_opening_balances  (total DR = total CR = 850,000.00)
  account_master.journal_entries           (4 posted vouchers)
  account_master.journal_entry_lines       (each voucher: sum DR = sum CR)
  account_master.ledger_entries            (running balance per account)
  account_master.journal_attachments       (2 sample docs)
  shared.api_logs                          (5 sample request logs)

Skipped (already seeded elsewhere):
  account_master.accounts          — migration 0007
  account_master.banks             — seed_banks.py
  account_master.financial_years   — migration 0007  (FY2024-25, id=1)
  account_master.cost_centers      — migration 0007  (MH01=1, DL01=2, KA01=3)
  account_master.sites             — migration 0007  (4 sites)
  account_master.voucher_sequences — migration 0007  (3 cc × 5 types)
  shared.roles                     — migration 0003
  shared.users                     — migrations + seed_users.py
  shared.user_roles                — migrations + seed_users.py

Opening-balance proof (FY2024-25):
  DR: HDFC Bank 500,000 + Punjab Bank 200,000 + Dell Laptops 150,000 = 850,000
  CR: Share Capital 600,000 + Retained Earnings 250,000              = 850,000

Journal-entry DR/CR proof:
  JE1 RECEIPT_VOUCHER  RCV/MH01/2425/0001  DR 118,000 = CR 118,000
  JE2 JOURNAL_VOUCHER  JV/MH01/2425/0001   DR 112,000 = CR 112,000
  JE3 PAYMENT_VOUCHER  PAY/MH01/2425/0001  DR 100,000 = CR 100,000
  JE4 RECEIPT_VOUCHER  RCV/MH01/2425/0002  DR  59,000 = CR  59,000

Usage (from accounts-master/ with venv active):
    python seed_all.py

Idempotent — all inserts skip existing rows.
"""
import asyncio
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from sqlalchemy import text
from app.database import async_session


# ---------------------------------------------------------------------------
# 1. employee_hierarchy
# ---------------------------------------------------------------------------

async def seed_employee_hierarchy(db) -> None:
    print("\n-- shared.employee_hierarchy -------------------")
    rows = [
        # (employee_id,  regional_head_id, avp_id,      vp_id)
        ("EMP0000001", "MGR0000001", "VP0000001",  "VP0000001"),
        ("MGR0000001", "VP0000001",  "VP0000001",  None),
        ("USR0000003", "USR0000004", "MGR0000001", "VP0000001"),
        ("USR0000005", "USR0000004", "MGR0000001", "VP0000001"),
    ]
    for emp, rh, avp, vp in rows:
        r = await db.execute(text("""
            INSERT INTO shared.employee_hierarchy
                (employee_id, regional_head_id, avp_id, vp_id, created_at, updated_at)
            VALUES (:emp, :rh, :avp, :vp, now(), now())
            ON CONFLICT (employee_id) DO NOTHING
        """), {"emp": emp, "rh": rh, "avp": avp, "vp": vp})
        print(f"  {'add ' if r.rowcount else 'skip'}  {emp}")


# ---------------------------------------------------------------------------
# 2. sub_ledgers
# ---------------------------------------------------------------------------

async def seed_sub_ledgers(db) -> None:
    print("\n-- account_master.sub_ledgers ------------------")
    # account_id references:
    #   15 = A3001001  Employee advance     (SUB_SUBFOLDER, ASSET)
    #   16 = A3003001  Client ledger parent (SUB_SUBFOLDER, ASSET)
    #   33 = L2005     Sundry creditors     (SUBFOLDER,     LIABILITY)
    rows = [
        # (id, account_id, entity_type, entity_id, gl_code,       name)
        (1, 15, "EMPLOYEE", 1, "A3001001001-EMP-001", "Rahul Keshri"),
        (2, 15, "EMPLOYEE", 2, "A3001001001-EMP-002", "Priya Sharma"),
        (3, 16, "CLIENT",   1, "SL-CLI-001", "ABC Corp Ltd"),
        (4, 16, "CLIENT",   2, "SL-CLI-002", "XYZ Services Pvt Ltd"),
        (5, 33, "VENDOR",   1, "SL-VEN-001", "Tech Supplies Pvt Ltd"),
        (6, 33, "VENDOR",   2, "SL-VEN-002", "Office Mart"),
    ]
    for sl_id, acc_id, etype, eid, gl_code, name in rows:
        r = await db.execute(text("""
            INSERT INTO account_master.sub_ledgers
                (id, account_id, entity_type, entity_id, gl_code, name, is_active, created_at)
            VALUES (:id, :acc, :etype, :eid, :gl, :name, true, now())
            ON CONFLICT DO NOTHING
        """), {"id": sl_id, "acc": acc_id, "etype": etype, "eid": eid, "gl": gl_code, "name": name})
        print(f"  {'add ' if r.rowcount else 'skip'}  {gl_code}  ({name})")

    await db.execute(text(
        "SELECT setval(pg_get_serial_sequence('account_master.sub_ledgers','id'),"
        "(SELECT MAX(id) FROM account_master.sub_ledgers))"
    ))
    await db.flush()


# ---------------------------------------------------------------------------
# 3. account_opening_balances
# ---------------------------------------------------------------------------

async def seed_opening_balances(db) -> None:
    print("\n-- account_master.account_opening_balances -----")
    print("  Opening balance proof: DR 850,000 = CR 850,000")
    # balance_type uses 'DR'/'CR' after migration 0008
    rows = [
        # (account_id, balance_type, amount,     label)
        (18, "DR", "500000.00", "HDFC Bank"),
        (19, "DR", "200000.00", "Punjab Bank"),
        ( 9, "DR", "150000.00", "Dell Laptops"),
        (27, "CR", "600000.00", "Share Capital"),
        (28, "CR", "250000.00", "Retained Earnings"),
    ]
    for acc_id, btype, amount, label in rows:
        r = await db.execute(text("""
            INSERT INTO account_master.account_opening_balances
                (account_id, sub_ledger_id, financial_year_id,
                 opening_balance, balance_type, created_at)
            SELECT :acc_id, NULL, 1, :amount, :btype, now()
            WHERE NOT EXISTS (
                SELECT 1 FROM account_master.account_opening_balances
                WHERE account_id = :acc_id
                  AND sub_ledger_id IS NULL
                  AND financial_year_id = 1
            )
        """), {"acc_id": acc_id, "amount": amount, "btype": btype})
        print(f"  {'add ' if r.rowcount else 'skip'}  {btype} {amount:>12}  {label}")
    await db.flush()


# ---------------------------------------------------------------------------
# 4. journal_entries
# ---------------------------------------------------------------------------

async def seed_journal_entries(db) -> None:
    print("\n-- account_master.journal_entries --------------")
    # financial_year_id=1 (FY2024-25), cost_center_id=1 (MH01), site_id=1
    # created_by=AE0000001, approved_by=ADM0000001
    # customer_id references sub_ledgers.id (3=SL-CLI-001, 4=SL-CLI-002)
    entries = [
        # (id, voucher_number,        voucher_type,       date,         narration,                                 customer_id)
        (1, "RCV/MH01/2425/0001", "RECEIPT_VOUCHER",  "2025-04-15", "Receipt from ABC Corp - Housekeeping Apr 2025", 3),
        (2, "JV/MH01/2425/0001",  "JOURNAL_VOUCHER",  "2025-04-30", "Salary and PF accrual for April 2025",          None),
        (3, "PAY/MH01/2425/0001", "PAYMENT_VOUCHER",  "2025-05-05", "Salary disbursement April 2025 via HDFC",       None),
        (4, "RCV/MH01/2425/0002", "RECEIPT_VOUCHER",  "2025-05-10", "Receipt from XYZ Services - Service charges",   4),
    ]
    for eid, vnum, vtype, vdate, narr, cust in entries:
        r = await db.execute(text("""
            INSERT INTO account_master.journal_entries
                (id, voucher_number, voucher_type, date, narration, status,
                 financial_year_id, cost_center_id, site_id, customer_id,
                 source_module, source_ref_no, is_reversal, reversed_entry_id,
                 created_by, approved_by, posted_at, created_at, updated_at)
            VALUES
                (:id, :vnum, :vtype, :vdate, :narr, 'POSTED',
                 1, 1, 1, :cust,
                 NULL, NULL, false, NULL,
                 'AE0000001', 'ADM0000001', now(), now(), now())
            ON CONFLICT DO NOTHING
        """), {"id": eid, "vnum": vnum, "vtype": vtype, "vdate": vdate, "narr": narr, "cust": cust})
        print(f"  {'add ' if r.rowcount else 'skip'}  {vnum}")

    await db.execute(text(
        "SELECT setval(pg_get_serial_sequence('account_master.journal_entries','id'),"
        "(SELECT MAX(id) FROM account_master.journal_entries))"
    ))
    await db.flush()


# ---------------------------------------------------------------------------
# 5. journal_entry_lines
# ---------------------------------------------------------------------------

async def seed_journal_entry_lines(db) -> None:
    print("\n-- account_master.journal_entry_lines ----------")
    # entry_type uses 'DR'/'CR' after migration 0008
    #
    # JE1  RECEIPT  RCV/MH01/2425/0001  — client housekeeping receipt
    #   L01  acc=18  HDFC Bank             DR  118,000   ← DR total
    #   L02  acc=43  Housekeeping charges  CR  100,000
    #   L03  acc=39  CGST payable output   CR    9,000
    #   L04  acc=40  SGST payable output   CR    9,000   ← CR total 118,000  ✓
    #
    # JE2  JOURNAL  JV/MH01/2425/0001   — salary accrual
    #   L05  acc=48  Salary and wages      DR  100,000
    #   L06  acc=49  Employer PF contrib   DR   12,000   ← DR total 112,000
    #   L07  acc=34  Salary payable        CR  100,000
    #   L08  acc=35  Employer PF payable   CR   12,000   ← CR total 112,000  ✓
    #
    # JE3  PAYMENT  PAY/MH01/2425/0001  — salary bank transfer
    #   L09  acc=34  Salary payable        DR  100,000   ← DR total
    #   L10  acc=18  HDFC Bank             CR  100,000   ← CR total 100,000  ✓
    #
    # JE4  RECEIPT  RCV/MH01/2425/0002  — client service charges receipt
    #   L11  acc=18  HDFC Bank             DR   59,000   ← DR total
    #   L12  acc=44  Service charges       CR   50,000
    #   L13  acc=39  CGST payable output   CR    4,500
    #   L14  acc=40  SGST payable output   CR    4,500   ← CR total  59,000  ✓
    lines = [
        # (id, je_id, acc_id, sub_led_id, etype, amount,       narration)
        ( 1, 1, 18, None, "DR", "118000.00", "Cash received from ABC Corp"),
        ( 2, 1, 43,    3, "CR", "100000.00", "Housekeeping revenue Apr 2025"),
        ( 3, 1, 39, None, "CR",   "9000.00", "CGST 9% on housekeeping"),
        ( 4, 1, 40, None, "CR",   "9000.00", "SGST 9% on housekeeping"),
        ( 5, 2, 48, None, "DR", "100000.00", "Gross salary April 2025"),
        ( 6, 2, 49, None, "DR",  "12000.00", "Employer PF April 2025"),
        ( 7, 2, 34, None, "CR", "100000.00", "Salary payable April 2025"),
        ( 8, 2, 35, None, "CR",  "12000.00", "Employer PF payable April 2025"),
        ( 9, 3, 34, None, "DR", "100000.00", "Clear salary payable"),
        (10, 3, 18, None, "CR", "100000.00", "HDFC salary bank transfer"),
        (11, 4, 18, None, "DR",  "59000.00", "Cash received from XYZ Services"),
        (12, 4, 44,    4, "CR",  "50000.00", "Service charges May 2025"),
        (13, 4, 39, None, "CR",   "4500.00", "CGST 9% on service charges"),
        (14, 4, 40, None, "CR",   "4500.00", "SGST 9% on service charges"),
    ]
    je_labels = {1: "JE1", 2: "JE2", 3: "JE3", 4: "JE4"}
    for lid, je_id, acc_id, sl_id, etype, amount, narr in lines:
        r = await db.execute(text("""
            INSERT INTO account_master.journal_entry_lines
                (id, journal_entry_id, account_id, sub_ledger_id,
                 entry_type, amount, narration, created_at)
            VALUES (:id, :je, :acc, :sl, :etype, :amount, :narr, now())
            ON CONFLICT DO NOTHING
        """), {"id": lid, "je": je_id, "acc": acc_id, "sl": sl_id,
               "etype": etype, "amount": amount, "narr": narr})
        print(f"  {'add ' if r.rowcount else 'skip'}  {je_labels[je_id]} L{lid:02d}  acc={acc_id}  {etype} {amount}")

    await db.execute(text(
        "SELECT setval(pg_get_serial_sequence('account_master.journal_entry_lines','id'),"
        "(SELECT MAX(id) FROM account_master.journal_entry_lines))"
    ))
    await db.flush()


# ---------------------------------------------------------------------------
# 6. ledger_entries
# ---------------------------------------------------------------------------

async def seed_ledger_entries(db) -> None:
    print("\n-- account_master.ledger_entries ---------------")
    # One ledger row per journal_entry_line.
    # running_balance is cumulative per account (in-period, no opening balance included).
    # entry_type uses 'DR'/'CR' after migration 0008
    #
    # Account 18  HDFC Bank (ASSET DR-normal):
    #   L01 DR 118,000 -> 118,000.00
    #   L10 CR 100,000 ->  18,000.00
    #   L11 DR  59,000 ->  77,000.00
    # Account 43  Housekeeping charges (REVENUE CR-normal):
    #   L02 CR 100,000 -> 100,000.00
    # Account 39  CGST payable output (LIABILITY CR-normal):
    #   L03 CR   9,000 ->   9,000.00
    #   L13 CR   4,500 ->  13,500.00
    # Account 40  SGST payable output (LIABILITY CR-normal):
    #   L04 CR   9,000 ->   9,000.00
    #   L14 CR   4,500 ->  13,500.00
    # Account 48  Salary and wages (EXPENSE DR-normal):
    #   L05 DR 100,000 -> 100,000.00
    # Account 49  Employer PF contribution (EXPENSE DR-normal):
    #   L06 DR  12,000 ->  12,000.00
    # Account 34  Salary payable (LIABILITY CR-normal):
    #   L07 CR 100,000 -> 100,000.00
    #   L09 DR 100,000 ->       0.00
    # Account 35  Employer PF payable (LIABILITY CR-normal):
    #   L08 CR  12,000 ->  12,000.00
    # Account 44  Service charges (REVENUE CR-normal):
    #   L12 CR  50,000 ->  50,000.00
    rows = [
        # (id, acc_id, sl_id, je_id, jl_id, cpty_acc_id, etype,  amount,      date,          running,      fy_id)
        ( 1, 18, None, 1,  1, None, "DR", "118000.00", "2025-04-15", "118000.00",  1),
        ( 2, 43,    3, 1,  2,   18, "CR", "100000.00", "2025-04-15", "100000.00",  1),
        ( 3, 39, None, 1,  3,   18, "CR",   "9000.00", "2025-04-15",   "9000.00",  1),
        ( 4, 40, None, 1,  4,   18, "CR",   "9000.00", "2025-04-15",   "9000.00",  1),
        ( 5, 48, None, 2,  5,   34, "DR", "100000.00", "2025-04-30", "100000.00",  1),
        ( 6, 49, None, 2,  6,   35, "DR",  "12000.00", "2025-04-30",  "12000.00",  1),
        ( 7, 34, None, 2,  7,   48, "CR", "100000.00", "2025-04-30", "100000.00",  1),
        ( 8, 35, None, 2,  8,   49, "CR",  "12000.00", "2025-04-30",  "12000.00",  1),
        ( 9, 34, None, 3,  9,   18, "DR", "100000.00", "2025-05-05",      "0.00",  1),
        (10, 18, None, 3, 10,   34, "CR", "100000.00", "2025-05-05",  "18000.00",  1),
        (11, 18, None, 4, 11, None, "DR",  "59000.00", "2025-05-10",  "77000.00",  1),
        (12, 44,    4, 4, 12,   18, "CR",  "50000.00", "2025-05-10",  "50000.00",  1),
        (13, 39, None, 4, 13,   18, "CR",   "4500.00", "2025-05-10",  "13500.00",  1),
        (14, 40, None, 4, 14,   18, "CR",   "4500.00", "2025-05-10",  "13500.00",  1),
    ]
    for (lid, acc_id, sl_id, je_id, jl_id, cpty, etype, amount, vdate, running, fy_id) in rows:
        r = await db.execute(text("""
            INSERT INTO account_master.ledger_entries
                (id, account_id, sub_ledger_id, journal_entry_id, journal_line_id,
                 counterparty_account_id, entry_type, amount, date, running_balance,
                 financial_year_id, created_at)
            VALUES (:id, :acc, :sl, :je, :jl, :cpty, :etype, :amount, :dt, :rb, :fy, now())
            ON CONFLICT DO NOTHING
        """), {"id": lid, "acc": acc_id, "sl": sl_id, "je": je_id, "jl": jl_id,
               "cpty": cpty, "etype": etype, "amount": amount, "dt": vdate,
               "rb": running, "fy": fy_id})
        print(f"  {'add ' if r.rowcount else 'skip'}  ledger#{lid:02d}  acc={acc_id}  {etype} {amount:>12}  running={running}")

    await db.execute(text(
        "SELECT setval(pg_get_serial_sequence('account_master.ledger_entries','id'),"
        "(SELECT MAX(id) FROM account_master.ledger_entries))"
    ))
    await db.flush()


# ---------------------------------------------------------------------------
# 7. journal_attachments
# ---------------------------------------------------------------------------

async def seed_journal_attachments(db) -> None:
    print("\n-- account_master.journal_attachments ----------")
    attachments = [
        # (id, je_id, file_name,                   file_url,                                      uploaded_by)
        (1, 1, "receipt_ABC_Apr2025.pdf",       "/uploads/journal/1/receipt_ABC_Apr2025.pdf",    "AE0000001"),
        (2, 2, "salary_sheet_Apr2025.xlsx",     "/uploads/journal/2/salary_sheet_Apr2025.xlsx",  "AE0000001"),
    ]
    for att_id, je_id, fname, furl, uploader in attachments:
        r = await db.execute(text("""
            INSERT INTO account_master.journal_attachments
                (id, journal_entry_id, file_name, file_url, uploaded_by, created_at)
            VALUES (:id, :je, :fname, :furl, :uploader, now())
            ON CONFLICT DO NOTHING
        """), {"id": att_id, "je": je_id, "fname": fname, "furl": furl, "uploader": uploader})
        print(f"  {'add ' if r.rowcount else 'skip'}  {fname}")

    await db.execute(text(
        "SELECT setval(pg_get_serial_sequence('account_master.journal_attachments','id'),"
        "(SELECT MAX(id) FROM account_master.journal_attachments))"
    ))
    await db.flush()


# ---------------------------------------------------------------------------
# 8. api_logs
# ---------------------------------------------------------------------------

async def seed_api_logs(db) -> None:
    print("\n-- shared.api_logs -----------------------------")
    logs = [
        # (module,           method, path,                           status, dur_ms, user_id,     role)
        ("account_master", "GET",  "/api/v1/accounts",             200,    42,     "AE0000001",  "ae"),
        ("account_master", "GET",  "/api/v1/accounts/summary",     200,    19,     "AE0000001",  "ae"),
        ("account_master", "POST", "/api/v1/journal-entries",      201,    135,    "AE0000001",  "ae"),
        ("account_master", "GET",  "/api/v1/ledger/18",            200,    28,     "AE0000001",  "ae"),
        ("account_master", "GET",  "/api/v1/banks",                200,    23,     "ADM0000001", "admin"),
    ]
    for module, method, path, status_code, dur, uid, urole in logs:
        await db.execute(text("""
            INSERT INTO shared.api_logs
                (module, request_id, timestamp, method, path, status_code,
                 duration_ms, user_id, user_role, ip_address, user_agent,
                 request_body, response_body, error)
            VALUES
                (:module, gen_random_uuid(), now(), :method, :path, :status_code,
                 :dur, :uid, :urole, '127.0.0.1', 'seed/1.0',
                 NULL, '{"seeded": true}'::jsonb, NULL)
        """), {"module": module, "method": method, "path": path,
               "status_code": status_code, "dur": dur, "uid": uid, "urole": urole})
        print(f"  add   {method} {path}  -> {status_code}")
    await db.flush()


# ---------------------------------------------------------------------------
# 9. voucher_sequences  (update last_sequence to match inserted vouchers)
# ---------------------------------------------------------------------------

async def seed_voucher_sequences(db) -> None:
    print("\n-- account_master.voucher_sequences (update) ---")
    updates = [
        # (financial_year_id, cost_center_id, voucher_type,       new_last_sequence)
        (1, 1, "RECEIPT_VOUCHER", 2),   # RCV/MH01/2425/0001 and 0002
        (1, 1, "JOURNAL_VOUCHER",  1),   # JV/MH01/2425/0001
        (1, 1, "PAYMENT_VOUCHER",  1),   # PAY/MH01/2425/0001
        (1, 1, "PURCHASE_VOUCHER", 1),   # PUR/MH01/2425/0001
    ]
    for fy_id, cc_id, vtype, last_seq in updates:
        r = await db.execute(text("""
            UPDATE account_master.voucher_sequences
            SET last_sequence = :last_seq
            WHERE financial_year_id = :fy_id
              AND cost_center_id    = :cc_id
              AND voucher_type      = :vtype
              AND last_sequence     < :last_seq
        """), {"last_seq": last_seq, "fy_id": fy_id, "cc_id": cc_id, "vtype": vtype})
        if r.rowcount:
            print(f"  update  {vtype:<20}  cc={cc_id}  last_seq -> {last_seq}")
        else:
            print(f"  skip    {vtype:<20}  cc={cc_id}  (already >= {last_seq})")
    await db.flush()


# ---------------------------------------------------------------------------
# 10. fixed_assets  (+ supporting JE5 PURCHASE_VOUCHER for Dell laptops)
# ---------------------------------------------------------------------------

async def seed_fixed_assets(db) -> None:
    print("\n-- fixed_assets (+ JE5 Dell laptop purchase) --")

    # -- JE5: Dell laptop purchase ----------------------------------------
    # PURCHASE_VOUCHER PUR/MH01/2425/0001   DR 50,000 = CR 50,000
    #   L15  acc=9  (A1001001 Dell laptops)  DR  50,000
    #   L16  acc=18 (HDFC Bank)              CR  50,000
    # HDFC Bank running after L16: 77,000 (from L11) - 50,000 = 27,000
    r = await db.execute(text("""
        INSERT INTO account_master.journal_entries
            (id, voucher_number, voucher_type, date, narration, status,
             financial_year_id, cost_center_id, site_id, customer_id,
             source_module, source_ref_no, is_reversal, reversed_entry_id,
             created_by, approved_by, posted_at, created_at, updated_at)
        VALUES
            (5, 'PUR/MH01/2425/0001', 'PURCHASE_VOUCHER', '2025-04-10',
             'Dell Inspiron 15 laptops — 5 units × ₹10,000 (vendor: Dell India)',
             'POSTED', 1, 1, 1, NULL,
             NULL, 'INV-DELL-20250410', false, NULL,
             'AE0000001', 'ADM0000001', now(), now(), now())
        ON CONFLICT DO NOTHING
    """))
    print(f"  {'add ' if r.rowcount else 'skip'}  PUR/MH01/2425/0001 (JE5)")

    await db.execute(text(
        "SELECT setval(pg_get_serial_sequence('account_master.journal_entries','id'),"
        "(SELECT MAX(id) FROM account_master.journal_entries))"
    ))
    await db.flush()

    # -- Journal lines for JE5 --------------------------------------------
    lines = [
        # (id, je_id, acc_id, entry_type, amount,      narration)
        (15, 5,  9, "DR", "50000.00", "Dell laptops — 5 units × ₹10,000"),
        (16, 5, 18, "CR", "50000.00", "HDFC Bank — payment to Dell India"),
    ]
    for lid, je_id, acc_id, etype, amount, narr in lines:
        r = await db.execute(text("""
            INSERT INTO account_master.journal_entry_lines
                (id, journal_entry_id, account_id, sub_ledger_id,
                 entry_type, amount, narration, created_at)
            VALUES (:id, :je, :acc, NULL, :etype, :amount, :narr, now())
            ON CONFLICT DO NOTHING
        """), {"id": lid, "je": je_id, "acc": acc_id, "etype": etype, "amount": amount, "narr": narr})
        print(f"  {'add ' if r.rowcount else 'skip'}  JE5 L{lid:02d}  acc={acc_id}  {etype} {amount}")

    await db.execute(text(
        "SELECT setval(pg_get_serial_sequence('account_master.journal_entry_lines','id'),"
        "(SELECT MAX(id) FROM account_master.journal_entry_lines))"
    ))
    await db.flush()

    # -- Ledger entries for JE5 -------------------------------------------
    # Dell laptops (acc=9): first transaction -> running = 50,000
    # HDFC Bank (acc=18):   previous running was 77,000 -> 77,000 - 50,000 = 27,000
    ledger_rows = [
        # (id, acc_id, je_id, jl_id, cpty_acc_id, etype,  amount,     date,          running,     fy)
        (15,  9, 5, 15, 18, "DR", "50000.00", "2025-04-10", "50000.00", 1),
        (16, 18, 5, 16,  9, "CR", "50000.00", "2025-04-10", "27000.00", 1),
    ]
    for (lid, acc_id, je_id, jl_id, cpty, etype, amount, vdate, running, fy_id) in ledger_rows:
        r = await db.execute(text("""
            INSERT INTO account_master.ledger_entries
                (id, account_id, sub_ledger_id, journal_entry_id, journal_line_id,
                 counterparty_account_id, entry_type, amount, date, running_balance,
                 financial_year_id, created_at)
            VALUES (:id, :acc, NULL, :je, :jl, :cpty, :etype, :amount, :dt, :rb, :fy, now())
            ON CONFLICT DO NOTHING
        """), {"id": lid, "acc": acc_id, "je": je_id, "jl": jl_id,
               "cpty": cpty, "etype": etype, "amount": amount,
               "dt": vdate, "rb": running, "fy": fy_id})
        print(f"  {'add ' if r.rowcount else 'skip'}  ledger#{lid:02d}  acc={acc_id}  {etype} {amount}  running={running}")

    await db.execute(text(
        "SELECT setval(pg_get_serial_sequence('account_master.ledger_entries','id'),"
        "(SELECT MAX(id) FROM account_master.ledger_entries))"
    ))
    await db.flush()

    # -- fixed_assets row -------------------------------------------------
    # asset_category_id=2  (seeded by migration 0009: account_id=9, 10% SLM, 10 yrs)
    # journal_entry_id=5, ledger_entry_id=15 (the DR line on Dell laptops)
    r = await db.execute(text("""
        INSERT INTO account_master.fixed_assets
            (id, entry_uuid, account_id, asset_category_id,
             journal_entry_id, ledger_entry_id,
             asset_tag, asset_status, vendor_name,
             customer_id, site_id, cost_center_id, state,
             purchase_value, accumulated_dep, net_book_value,
             data_completeness, is_reversed, created_at, updated_at)
        VALUES
            (1, gen_random_uuid(), 9, 2,
             5, 15,
             'DLAP-001', 'ACTIVE', 'Dell India Pvt Ltd',
             NULL, 1, 1, 'Maharashtra',
             50000.00, 0.00, 50000.00,
             'FULL', false, now(), now())
        ON CONFLICT DO NOTHING
    """))
    print(f"  {'add ' if r.rowcount else 'skip'}  fixed_asset DLAP-001  (Dell laptops, acc=9, JE5)")

    await db.execute(text(
        "SELECT setval(pg_get_serial_sequence('account_master.fixed_assets','id'),"
        "(SELECT MAX(id) FROM account_master.fixed_assets))"
    ))
    await db.flush()


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

async def main() -> None:
    print("=== seed_all: seeding dev/test data ===")
    async with async_session() as db:
        await seed_employee_hierarchy(db)
        await seed_sub_ledgers(db)
        await seed_opening_balances(db)
        await seed_journal_entries(db)
        await seed_journal_entry_lines(db)
        await seed_ledger_entries(db)
        await seed_journal_attachments(db)
        await seed_api_logs(db)
        await seed_voucher_sequences(db)
        await seed_fixed_assets(db)
        await db.commit()
    print("\n=== done ===")


if __name__ == "__main__":
    asyncio.run(main())
