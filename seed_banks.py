"""Seed dummy bank records for local dev/testing.

Usage: from accounts-master/ with venv active:
    python seed_banks.py

Idempotent — uses ON CONFLICT DO NOTHING throughout.

Migration 0007 already seeded two bank accounts under A3004001:
  A3004001001 = HDFC bank
  A3004001002 = Punjab bank

This script adds three more ACCOUNT nodes under that same parent,
then inserts five bank rows (two referencing existing ledgers,
three referencing the newly created ones).
"""
import asyncio
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from sqlalchemy import text

from app.database import async_session


# New ACCOUNT-level nodes to add under A3004001 ("Bank accounts", id=17)
# Migration 0007 already has A3004001001 (HDFC) and A3004001002 (Punjab).
NEW_ACCOUNT_NODES = [
    # (gl_code, name)
    ("A3004001003", "SBI Current A/C"),
    ("A3004001004", "ICICI Current A/C"),
    ("A3004001005", "Axis Current A/C"),
]

BANKS = [
    # (bank_code, gl_code, bank_name, account_number, ifsc_code, branch, current_balance)
    ("BNK0001", "A3004001001", "HDFC Bank",             "50100012345678",  "HDFC0001234", "Bandra Kurla Complex, Mumbai", 1250000.00),
    ("BNK0002", "A3004001002", "Punjab National Bank",  "1234567890",      "PUNB0001234", "Connaught Place, New Delhi",   875000.50),
    ("BNK0003", "A3004001003", "State Bank of India",   "00000123456789",  "SBIN0001234", "Connaught Place, New Delhi",   2100000.00),
    ("BNK0004", "A3004001004", "ICICI Bank",            "000705012345678", "ICIC0001234", "Nariman Point, Mumbai",        430000.75),
    ("BNK0005", "A3004001005", "Axis Bank",             "910010012345678", "UTIB0001234", "MG Road, Bengaluru",           620500.00),
]


async def main() -> None:
    async with async_session() as db:
        # ── 1. Insert new ACCOUNT nodes under A3004001 ─────────────────────
        for gl_code, name in NEW_ACCOUNT_NODES:
            result = await db.execute(
                text(
                    "INSERT INTO account_master.accounts "
                    "  (gl_code, name, account_type, nature, parent_id, is_leaf, is_active, created_at, updated_at) "
                    "SELECT :gl_code, :name, 'ACCOUNT', 'ASSET', id, true, true, now(), now() "
                    "FROM account_master.accounts WHERE gl_code = 'A3004001' "
                    "ON CONFLICT (gl_code) DO NOTHING"
                ),
                {"gl_code": gl_code, "name": name},
            )
            if result.rowcount:
                print(f"add   account {gl_code}  ({name})")
            else:
                print(f"skip  account {gl_code}  ({name}) — already exists")

        await db.flush()

        # ── 2. Insert bank rows ─────────────────────────────────────────────
        for bank_code, gl_code, bank_name, account_number, ifsc_code, branch, current_balance in BANKS:
            result = await db.execute(
                text(
                    "INSERT INTO account_master.banks "
                    "  (bank_code, gl_code, bank_name, account_number, ifsc_code, branch, current_balance, is_active, created_at, updated_at) "
                    "VALUES (:bank_code, :gl_code, :bank_name, :account_number, :ifsc_code, :branch, :current_balance, true, now(), now()) "
                    "ON CONFLICT (bank_code) DO UPDATE SET current_balance = EXCLUDED.current_balance"
                ),
                {
                    "bank_code": bank_code,
                    "gl_code": gl_code,
                    "bank_name": bank_name,
                    "account_number": account_number,
                    "ifsc_code": ifsc_code,
                    "branch": branch,
                    "current_balance": current_balance,
                },
            )
            print(f"upsert bank  {bank_code}  ({bank_name})  balance={current_balance:,.2f}")

        await db.commit()

    print("done.")


if __name__ == "__main__":
    asyncio.run(main())
