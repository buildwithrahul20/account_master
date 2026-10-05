import asyncio
import sys
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
from sqlalchemy import text
from app.database import async_session

async def check():
    async with async_session() as db:
        r = await db.execute(text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema='account_master' ORDER BY table_name"
        ))
        print("=== account_master tables ===")
        for row in r:
            print(" ", row[0])

        # Check if fixed_assets table exists before querying it
        exists = await db.scalar(text(
            "SELECT COUNT(*) FROM information_schema.tables "
            "WHERE table_schema='account_master' AND table_name='fixed_assets'"
        ))
        if exists:
            count = await db.scalar(text("SELECT COUNT(*) FROM account_master.fixed_assets"))
            print(f"\n=== fixed_assets rows: {count} ===")

            count2 = await db.scalar(text("SELECT COUNT(*) FROM account_master.asset_categories"))
            print(f"=== asset_categories rows: {count2} ===")

            r3 = await db.execute(text(
                "SELECT id, account_id, depreciation_method FROM account_master.asset_categories"
            ))
            for row in r3:
                print(f"  asset_category id={row[0]}  account_id={row[1]}  method={row[2]}")

            print("\n=== journal_entries rows ===")
            r4 = await db.execute(text(
                "SELECT id, voucher_number, voucher_type, status FROM account_master.journal_entries ORDER BY id"
            ))
            for row in r4:
                print(f"  id={row[0]}  {row[1]}  {row[2]}  {row[3]}")

            print("\n=== ledger_entries for account_id=8 (A1001 FA computers) ===")
            r5 = await db.execute(text(
                "SELECT id, journal_entry_id, entry_type, amount FROM account_master.ledger_entries WHERE account_id=8"
            ))
            rows5 = r5.fetchall()
            print(f"  count: {len(rows5)}")
            for row in rows5:
                print(f"  ledger#{row[0]}  je={row[1]}  {row[2]}  {row[3]}")
        else:
            print("\n!!! fixed_assets table does NOT exist — migration 0009 not applied !!!")

asyncio.run(check())
