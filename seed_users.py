"""Seed dev/test users for local work.

Usage: from accountMaster/ with venv active:
    python seed_users.py

Idempotent — skips users / role grants that already exist.

This script seeds org-level test users (employee/manager/vp_ops/ae). Procurement
test users (procurement_head, vendor, requestor, regional_manager, site_manager)
and the admin user are seeded by alembic migration `0003_rbac_roles_user_roles`.
"""
import asyncio
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from sqlalchemy import select

from app.database import async_session
from app.identity.models import User, UserRole
from app.shared.password import hash_password


TEST_USERS = [
    # (user_id, email, password, [namespaced roles])
    ("EMP0000001", "emp@smart.com", "emp", ["org:employee"]),
    ("MGR0000001", "mgr@smart.com", "mgr", ["org:manager"]),
    ("VP0000001",  "vp@smart.com",  "vp",  ["org:vp_ops"]),
    ("AE0000001",  "ae@smart.com",  "ae",  ["org:ae"]),
]


async def main():
    async with async_session() as db:
        for user_id, email, password, role_strings in TEST_USERS:
            existing = await db.get(User, user_id)
            if not existing:
                db.add(User(
                    user_id=user_id,
                    email=email,
                    password_hash=hash_password(password),
                    is_active=True,
                ))
                print(f"add   {user_id} ({email})")
            else:
                print(f"skip  {user_id} ({email}) — user already exists")

            for role_str in role_strings:
                module, role = role_str.split(":", 1)
                existing_grant = await db.get(UserRole, (user_id, module, role))
                if existing_grant:
                    print(f"  skip  grant {role_str} — already granted")
                    continue
                db.add(UserRole(user_id=user_id, module=module, role=role))
                print(f"  grant {role_str}")
        await db.commit()
    print("done.")


if __name__ == "__main__":
    asyncio.run(main())
