"""Production seed — employees + sub-ledgers.

Inserts all employees and their corresponding sub-ledger entries.
ONLY runs when APP_ENV=production is set in the environment.

Usage (from accounts-master/ with venv active):
    APP_ENV=production python seed_production_employees.py
"""
import asyncio
import os
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# ── Guard: production only ────────────────────────────────────────────────────
if os.getenv("APP_ENV", "").lower() != "production":
    print("ERROR: This script only runs in production.")
    print("       Set APP_ENV=production to proceed.")
    sys.exit(1)

from sqlalchemy import text
from app.database import async_session
from app.shared.password import hash_password

_PWD = hash_password("Test@123")

_EMPLOYEES = [
    # (employee_code, first_name, last_name, email, phone, department, designation, employment_type, joining_date, basic_salary, cost_center_id, site_id, branch_id, region)
    ("EMP0000001", "Arjun",   "Singh",     "arjun.singh@ismartfacitech.com",    "9810001001", "Operations", "Operation Executive", "FULL_TIME", "2024-01-15",  32000.00, 1, 1, 1, "NORTH"),
    ("EMP0000002", "Priya",   "Sharma",    "priya.sharma@ismartfacitech.com",   "9810001002", "Finance",    "Account Executive",   "FULL_TIME", "2024-02-10",  35000.00, 1, 2, 2, "EAST"),
    ("EMP0000003", "Rohit",   "Patel",     "rohit.patel@ismartfacitech.com",    "9810001003", "HR",         "HR Executive",        "FULL_TIME", "2024-03-05",  30000.00, 3, 3, 3, "WEST"),
    ("EMP0000004", "Sneha",   "Reddy",     "sneha.reddy@ismartfacitech.com",    "9810001004", "Administration", "Admin Executive", "FULL_TIME", "2024-04-20",  33000.00, 1, 4, 4, "SOUTH"),
    ("EMP0000005", "Rajesh",  "Mehta",     "rajesh.mehta@ismartfacitech.com",   "9810002001", "Operations", "REGIONAL_HEAD",       "FULL_TIME", "2023-01-10",  85000.00, 1, 1, 1, "NORTH"),
    ("EMP0000006", "Karthik", "Reddy",     "karthik.reddy@ismartfacitech.com",  "9810002004", "Operations", "REGIONAL_HEAD",       "FULL_TIME", "2023-04-25",  85000.00, 1, 4, 4, "SOUTH"),
    ("EMP0000007", "Ananya",  "Banerjee",  "ananya.banerjee@ismartfacitech.com","9810002002", "Operations", "REGIONAL_HEAD",       "FULL_TIME", "2023-02-15",  85000.00, 2, 2, 2, "EAST"),
    ("EMP0000008", "Vikram",  "Patel",     "vikram.patel@ismartfacitech.com",   "9810002003", "Operations", "REGIONAL_HEAD",       "FULL_TIME", "2023-03-20",  85000.00, 3, 3, 3, "WEST"),
    ("EMP0000009", "Amit",    "Khanna",    "amit.khanna@ismartfacitech.com",    "9810003001", "Operations", "AVP_OPERATIONS",      "FULL_TIME", "2022-01-12", 125000.00, 1, 1, 1, "NORTH"),
    ("EMP0000010", "Raghav",  "Iyer",      "raghav.iyer@ismartfacitech.com",    "9810003004", "Operations", "AVP_OPERATIONS",      "FULL_TIME", "2022-04-10", 125000.00, 1, 4, 4, "SOUTH"),
    ("EMP0000011", "Neha",    "Mukherjee", "neha.mukherjee@ismartfacitech.com", "9810003002", "Operations", "AVP_OPERATIONS",      "FULL_TIME", "2022-02-18", 125000.00, 2, 2, 2, "EAST"),
    ("EMP0000012", "Sandeep", "Desai",     "sandeep.desai@ismartfacitech.com",  "9810003003", "Operations", "AVP_OPERATIONS",      "FULL_TIME", "2022-03-22", 125000.00, 1, 3, 3, "WEST"),
    ("EMP0000013", "Manish",  "Kumar",     "manish.kumar@ismartfacitech.com",   "9810004001", "Operations", "Supervisor",          "FULL_TIME", "2024-01-08",  45000.00, 1, 1, 1, "NORTH"),
    ("EMP0000014", "Praveen", "Nair",      "praveen.nair@ismartfacitech.com",   "9810004004", "Operations", "Supervisor",          "FULL_TIME", "2024-04-22",  45000.00, 2, 4, 4, "SOUTH"),
    ("EMP0000015", "Sourav",  "Das",       "sourav.das@ismartfacitech.com",     "9810004002", "Operations", "Supervisor",          "FULL_TIME", "2024-02-14",  45000.00, 2, 2, 2, "EAST"),
    ("EMP0000016", "Nilesh",  "Shah",      "nilesh.shah@ismartfacitech.com",    "9810004003", "Operations", "Supervisor",          "FULL_TIME", "2024-03-18",  45000.00, 1, 3, 3, "WEST"),
    ("EMP0000017", "Rakesh",  "Malhotra",  "rakesh.malhotra@ismartfacitech.com","9810005001", "Operations", "VP_OPERATIONS",       "FULL_TIME", "2021-01-11", 180000.00, 1, 1, 1, "NORTH"),
    ("EMP0000018", "Ankit",   "Verma",     "ankit.verma@ismartfacitech.com",    "9810006001", "Accounts",   "ACCOUNT_EXECUTIVE",   "FULL_TIME", "2024-05-06",  38000.00, 1, 1, 1, "NORTH"),
    ("EMP0000019", "Deepak",  "Sharma",    "deepak.sharma@ismartfacitech.com",  "9810007001", "Accounts",   "ACCOUNT_MANAGER",     "FULL_TIME", "2023-06-10",  70000.00, 1, 1, 1, "NORTH"),
    ("EMP0000020", "Sachin",  "Agarwal",   "sachin.agarwal@ismartfacitech.com", "9810008001", "Accounts",   "BILLING_MANAGER",     "FULL_TIME", "2023-05-08",  75000.00, 1, 1, 1, "NORTH"),
    ("EMP0000021", "Sanjay",  "Bhatia",    "sanjay.bhatia@ismartfacitech.com",  "9810009001", "Finance",    "FINANCIAL_HEAD",      "FULL_TIME", "2022-01-15", 150000.00, 1, 1, 1, "NORTH"),
]


async def main() -> None:
    async with async_session() as db:

        # Resolve parent account for employee sub-ledgers
        row = (await db.execute(
            text("SELECT id FROM account_master.accounts WHERE gl_code = 'A3001001'")
        )).one_or_none()

        if row is None:
            print("ERROR: Parent account A3001001 not found. Run COA seed first.")
            sys.exit(1)

        account_id = row.id
        print(f"Parent account A3001001 resolved → id={account_id}\n")

        created = skipped = 0

        for emp in _EMPLOYEES:
            (
                employee_code, first_name, last_name, email, phone,
                department, designation, employment_type, joining_date,
                basic_salary, cost_center_id, site_id, branch_id, region,
            ) = emp

            # Insert employee
            result = await db.execute(text("""
                INSERT INTO shared.employees (
                    employee_code, first_name, last_name,
                    email, phone, department, designation,
                    employment_type, joining_date, basic_salary,
                    cost_center_id, site_id, branch_id,
                    username, password, region, is_active
                ) VALUES (
                    :employee_code, :first_name, :last_name,
                    :email, :phone, :department, :designation,
                    :employment_type, :joining_date, :basic_salary,
                    :cost_center_id, :site_id, :branch_id,
                    :email, :password, :region, TRUE
                )
                ON CONFLICT (employee_code) DO NOTHING
                RETURNING id
            """), {
                "employee_code": employee_code,
                "first_name":    first_name,
                "last_name":     last_name,
                "email":         email,
                "phone":         phone,
                "department":    department,
                "designation":   designation,
                "employment_type": employment_type,
                "joining_date":  joining_date,
                "basic_salary":  basic_salary,
                "cost_center_id": cost_center_id,
                "site_id":       site_id,
                "branch_id":     branch_id,
                "password":      _PWD,
                "region":        region,
            })

            row = result.fetchone()
            if row is None:
                print(f"  skip  {employee_code}  {first_name} {last_name}")
                skipped += 1
                continue

            emp_id = row.id

            # Insert sub-ledger
            await db.execute(text("""
                INSERT INTO account_master.sub_ledgers
                    (account_id, entity_type, entity_id, gl_code, name, is_active, created_at)
                VALUES
                    (:account_id, 'EMPLOYEE', :entity_id, :gl_code, :name, TRUE, now())
                ON CONFLICT (entity_type, entity_id) DO NOTHING
            """), {
                "account_id": account_id,
                "entity_id":  str(emp_id),
                "gl_code":    f"A3001001001-EMP-{emp_id:03d}",
                "name":       f"Employee Advance - {first_name} {last_name}",
            })

            print(f"  created  {employee_code}  {first_name} {last_name}  [{region}]  id={emp_id}")
            created += 1

        await db.commit()

    print(f"\nDone. created={created}  skipped={skipped}")


if __name__ == "__main__":
    asyncio.run(main())
