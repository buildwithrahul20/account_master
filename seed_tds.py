"""seed_tds.py — Seed TDS Receivable (A3006001) test data.

Creates three journal entries that post to A3006001:
  JE6  JV/MH01/2425/0002  2024-05-15  TDS deducted by Acme Corp        DR 10,000  (Q1)
  JE7  JV/MH01/2425/0003  2024-08-20  TDS deducted by Global Tech       DR  5,000  (Q2)
  JE8  JV/MH01/2425/0004  2024-11-10  ITR Q1 adjustment credit          CR 10,000  (Q3)

Running balance proof for A3006001 (account_id=20):
  After JE6:  0 + 10,000             = 10,000 DR
  After JE7:  10,000 + 5,000         = 15,000 DR
  After JE8:  15,000 - 10,000        =  5,000 DR

Footer proof:
  totalGrossAmount      = 500,000 + 250,000 + 0     = 750,000
  totalTdsDebit         = 10,000 + 5,000             =  15,000
  totalCredit           = 10,000                     =  10,000
  closingRunningBalance = 15,000 - 10,000            =   5,000

Accounts used (from migration 0007):
  20  A3006001  TDS receivable asset   ASSET leaf
  43  R1001001  Housekeeping charges   REVENUE leaf  (counterparty for JE6)
  44  R1001003  Service charges        REVENUE leaf  (counterparty for JE7)
  18  A3004001001 HDFC bank            ASSET leaf    (counterparty for JE8 credit claim)

Usage (from accounts-master/ with venv active):
    python seed_tds.py

Idempotent — all inserts skip existing rows via ON CONFLICT DO NOTHING.
"""
import asyncio
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from sqlalchemy import text
from app.database import async_session


# ---------------------------------------------------------------------------
# 1. Journal Entries (JE6, JE7, JE8)
# ---------------------------------------------------------------------------

async def seed_tds_journal_entries(db) -> None:
    print("\n-- account_master.journal_entries (TDS) --------")
    entries = [
        # (id, voucher_number,         voucher_type,     date,           narration,                                             cust_id)
        (6, "JV/MH01/2425/0002", "JOURNAL_VOUCHER", "2024-05-15", "TDS deducted by Acme Corp on Invoice #INV-2024-001",    3),
        (7, "JV/MH01/2425/0003", "JOURNAL_VOUCHER", "2024-08-20", "TDS deducted by Global Tech on Invoice #INV-2024-002",  4),
        (8, "JV/MH01/2425/0004", "JOURNAL_VOUCHER", "2024-11-10", "TDS credit claimed in ITR — Q1 adjustment",             None),
    ]
    for eid, vnum, vtype, vdate, narr, cust in entries:
        r = await db.execute(text("""
            INSERT INTO account_master.journal_entries
                (id, voucher_number, voucher_type, date, narration, status,
                 financial_year_id, cost_center_id, site_id, customer_id,
                 source_module, source_ref_no, ref_no, is_reversal, reversed_entry_id,
                 created_by, approved_by, posted_at, created_at, updated_at)
            VALUES
                (:id, :vnum, :vtype, :vdate, :narr, 'POSTED',
                 1, 1, 1, :cust,
                 'COMMERCIAL', NULL, NULL, false, NULL,
                 'AE0000001', 'ADM0000001', now(), now(), now())
            ON CONFLICT DO NOTHING
        """), {"id": eid, "vnum": vnum, "vtype": vtype, "vdate": vdate,
               "narr": narr, "cust": cust})
        print(f"  {'add ' if r.rowcount else 'skip'}  {vnum}")

    await db.execute(text(
        "SELECT setval(pg_get_serial_sequence('account_master.journal_entries','id'),"
        "(SELECT MAX(id) FROM account_master.journal_entries))"
    ))
    await db.flush()


# ---------------------------------------------------------------------------
# 2. Journal Entry Lines
# ---------------------------------------------------------------------------

async def seed_tds_journal_lines(db) -> None:
    print("\n-- account_master.journal_entry_lines (TDS) ----")
    # JE6  TDS Acme Corp: DR A3006001 10,000 / CR R1001001 (Housekeeping) 10,000
    # JE7  TDS Global:    DR A3006001  5,000 / CR R1001003 (Service)       5,000
    # JE8  ITR Adj:       DR A3004001001 (HDFC) 10,000 / CR A3006001     10,000
    lines = [
        # (id, je_id, acc_id, sl_id,  etype, amount,      narration)
        (17, 6, 20, None, "DR", "10000.00", "TDS receivable — Acme Corp deduction"),
        (18, 6, 43,    3, "CR", "10000.00", "TDS on housekeeping Invoice #INV-2024-001"),
        (19, 7, 20, None, "DR",  "5000.00", "TDS receivable — Global Tech deduction"),
        (20, 7, 44,    4, "CR",  "5000.00", "TDS on service Invoice #INV-2024-002"),
        (21, 8, 18, None, "DR", "10000.00", "HDFC — ITR Q1 TDS refund received"),
        (22, 8, 20, None, "CR", "10000.00", "TDS receivable offset — Q1 ITR claim"),
    ]
    je_labels = {6: "JE6", 7: "JE7", 8: "JE8"}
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
# 3. Ledger Entries
# ---------------------------------------------------------------------------

async def seed_tds_ledger_entries(db) -> None:
    print("\n-- account_master.ledger_entries (TDS) ---------")
    # Running balance for A3006001 (account_id=20) — starts at 0 (no prior entries):
    #   LE17  DR 10,000  running = 10,000.00
    #   LE19  DR  5,000  running = 15,000.00
    #   LE21  CR 10,000  running =  5,000.00
    #
    # HDFC Bank (account_id=18) previous running = 27,000 (after seed_all + fixed_assets):
    #   LE22  DR 10,000  running = 37,000.00
    rows = [
        # (id, acc_id, sl_id, je_id, jl_id, cpty_acc_id, etype,  amount,      date,          running,       fy_id)
        (17, 20, None, 6, 17, 43, "DR", "10000.00", "2024-05-15", "10000.00", 1),
        (18, 43,    3, 6, 18, 20, "CR", "10000.00", "2024-05-15", "110000.00", 1),
        (19, 20, None, 7, 19, 44, "DR",  "5000.00", "2024-08-20", "15000.00", 1),
        (20, 44,    4, 7, 20, 20, "CR",  "5000.00", "2024-08-20", "55000.00", 1),
        (21, 20, None, 8, 22, 18, "CR", "10000.00", "2024-11-10",  "5000.00", 1),
        (22, 18, None, 8, 21, 20, "DR", "10000.00", "2024-11-10", "37000.00", 1),
    ]
    for (lid, acc_id, sl_id, je_id, jl_id, cpty, etype, amount, vdate, running, fy_id) in rows:
        r = await db.execute(text("""
            INSERT INTO account_master.ledger_entries
                (id, account_id, sub_ledger_id, journal_entry_id, journal_line_id,
                 counterparty_account_id, entry_type, amount, date, running_balance,
                 status, financial_year_id, created_at)
            VALUES (:id, :acc, :sl, :je, :jl, :cpty, :etype, :amount, :dt, :rb,
                    'POSTED', :fy, now())
            ON CONFLICT DO NOTHING
        """), {"id": lid, "acc": acc_id, "sl": sl_id, "je": je_id, "jl": jl_id,
               "cpty": cpty, "etype": etype, "amount": amount,
               "dt": vdate, "rb": running, "fy": fy_id})
        print(f"  {'add ' if r.rowcount else 'skip'}  ledger#{lid:02d}  acc={acc_id}  {etype} {amount:>12}  running={running}")

    await db.execute(text(
        "SELECT setval(pg_get_serial_sequence('account_master.ledger_entries','id'),"
        "(SELECT MAX(id) FROM account_master.ledger_entries))"
    ))
    await db.flush()


# ---------------------------------------------------------------------------
# 4. TDS Receivable Entries (the specialized metadata rows)
# ---------------------------------------------------------------------------

async def seed_tds_receivable_entries(db) -> None:
    print("\n-- account_master.tds_receivable_entries --------")
    # account_id=20 (A3006001) confirmed from migration 0007 seed
    entries = [
        # (id, acc_id, le_id, je_id, client_name,                   client_tan,    client_pan,    section, gross_amount)
        (1, 20, 17, 6, "Acme Corp Pvt Ltd",               "MUMR12345A", "AAACC1234D", None, "500000.00"),
        (2, 20, 19, 7, "Global Tech Solutions Pvt Ltd",   "DELG56789B", "BBBGG5678E", None, "250000.00"),
        (3, 20, 21, 8, None,                               None,         None,         None,   "0.00"),
    ]
    for tid, acc_id, le_id, je_id, cname, ctan, cpan, section, gross in entries:
        r = await db.execute(text("""
            INSERT INTO account_master.tds_receivable_entries
                (id, account_id, ledger_entry_id, journal_entry_id,
                 client_name, client_tan, client_pan, section,
                 gross_amount, created_at, updated_at)
            VALUES (:id, :acc, :le, :je, :cname, :ctan, :cpan, :section,
                    :gross, now(), now())
            ON CONFLICT DO NOTHING
        """), {"id": tid, "acc": acc_id, "le": le_id, "je": je_id,
               "cname": cname, "ctan": ctan, "cpan": cpan,
               "section": section, "gross": gross})
        label = cname or "ITR adjustment"
        print(f"  {'add ' if r.rowcount else 'skip'}  tds#{tid}  {label}  gross={gross}")

    await db.execute(text(
        "SELECT setval(pg_get_serial_sequence('account_master.tds_receivable_entries','id'),"
        "(SELECT MAX(id) FROM account_master.tds_receivable_entries))"
    ))
    await db.flush()


# ---------------------------------------------------------------------------
# 5. Voucher sequences — advance JV counter for MH01
# ---------------------------------------------------------------------------

async def seed_tds_voucher_sequences(db) -> None:
    print("\n-- account_master.voucher_sequences (TDS update) -")
    r = await db.execute(text("""
        UPDATE account_master.voucher_sequences
        SET last_sequence = 4
        WHERE financial_year_id = 1
          AND cost_center_id    = 1
          AND voucher_type      = 'JOURNAL_VOUCHER'
          AND last_sequence     < 4
    """))
    if r.rowcount:
        print("  update  JOURNAL_VOUCHER  cc=1  last_seq -> 4")
    else:
        print("  skip    JOURNAL_VOUCHER  cc=1  (already >= 4)")
    await db.flush()


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

async def main() -> None:
    print("=== seed_tds: seeding TDS Receivable test data ===")
    async with async_session() as db:
        await seed_tds_journal_entries(db)
        await seed_tds_journal_lines(db)
        await seed_tds_ledger_entries(db)
        await seed_tds_receivable_entries(db)
        await seed_tds_voucher_sequences(db)
        await db.commit()
    print("\n=== done ===")
    print("\nTest endpoints:")
    print("  GET /api/v1/master/ledger/tds-receivable/A3006001/header")
    print("  GET /api/v1/master/ledger/tds-receivable/A3006001/entries")
    print("  GET /api/v1/master/ledger/tds-receivable/A3006001/entries?quarter=1")
    print("  GET /api/v1/master/ledger/tds-receivable/A3006001/footer")


if __name__ == "__main__":
    asyncio.run(main())
