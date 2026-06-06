"""Seed sub-ledger entries for every employee in shared.employees.

Creates one account_master.sub_ledgers row per employee under the
Employee Advance parent account (A3001001).

GL code format: A3001001001-EMP-{employee.id:03d}
  e.g. employee id=1  -> A3001001001-EMP-001
       employee id=12 -> A3001001001-EMP-012

Idempotent — uses ON CONFLICT DO NOTHING.

Usage (from accounts-master/ with venv active):
    python seed_employee_sub_ledgers.py
"""
import asyncio
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from sqlalchemy import text

from app.database import async_session

EMPLOYEE_ADVANCE_GL = "A3001001"


async def main() -> None:
    async with async_session() as db:

        # Resolve the account_id for Employee Advance parent account
        row = (
            await db.execute(
                text(
                    "SELECT id FROM account_master.accounts WHERE gl_code = :gl"
                ),
                {"gl": EMPLOYEE_ADVANCE_GL},
            )
        ).one_or_none()

        if row is None:
            print(f"ERROR: Account '{EMPLOYEE_ADVANCE_GL}' not found in chart of accounts.")
            return

        account_id = row.id
        print(f"Parent account: {EMPLOYEE_ADVANCE_GL}  (id={account_id})")
        print()

        # Fetch all employees
        employees = (
            await db.execute(
                text(
                    "SELECT id, first_name, last_name, employee_code, is_active "
                    "FROM shared.employees ORDER BY id"
                )
            )
        ).fetchall()

        if not employees:
            print("No employees found in shared.employees.")
            return

        created = 0
        skipped = 0

        for emp in employees:
            gl_code = f"A3001001001-EMP-{emp.id:03d}"
            name    = f"Employee Advance - {emp.first_name} {emp.last_name}"

            result = await db.execute(
                text(
                    "INSERT INTO account_master.sub_ledgers "
                    "  (account_id, entity_type, entity_id, gl_code, name, is_active, created_at) "
                    "VALUES "
                    "  (:account_id, 'EMPLOYEE', :entity_id, :gl_code, :name, true, now()) "
                    "ON CONFLICT (entity_type, entity_id) DO NOTHING"
                ),
                {
                    "account_id": account_id,
                    "entity_id":  str(emp.id),
                    "gl_code":    gl_code,
                    "name":       name,
                },
            )

            if result.rowcount:
                print(f"  created  {gl_code}  ->  {name}  (employee_code={emp.employee_code})")
                created += 1
            else:
                print(f"  skip     {gl_code}  ->  already exists")
                skipped += 1

        await db.commit()

    print()
    print(f"Done. created={created}  skipped={skipped}")


if __name__ == "__main__":
    asyncio.run(main())
