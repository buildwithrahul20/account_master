import asyncio
import os
import sys
from logging.config import fileConfig

# Ensure the project root is on sys.path so `app` is importable when
# Alembic is invoked from any working directory.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Windows: psycopg async requires SelectorEventLoop
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config
from alembic import context

from app.config import settings
from app.database import Base

# Import all models so Alembic's autogenerate detects them.
from app.logging.models import ApiLog                                    # noqa: F401
from app.identity.models import User, Role, UserRole, EmployeeHierarchy  # noqa: F401
from app.master.accounts.models import Account                           # noqa: F401
from app.master.banks.models import AcmBank                             # noqa: F401
from app.master.financial_years.models import FinancialYear             # noqa: F401
from app.master.cost_centers.models import CostCenter                   # noqa: F401
from app.master.sites.models import Site                                 # noqa: F401
from app.master.voucher_sequences.models import VoucherSequence         # noqa: F401
from app.master.voucher_counters.models import VoucherCounter           # noqa: F401
from app.ledger.models import SubLedger, AccountOpeningBalance           # noqa: F401
from app.master.ledger.models import (                                   # noqa: F401
    AssetCategory, FixedAsset, PrepaidExpense,
    TdsReceivableEntry, TdsPayableEntry, Client, Vendor,
)
from app.journal.models import (                                         # noqa: F401
    JournalEntry, JournalEntryLine, LedgerEntry, JournalAttachment,
)

config = context.config
config.set_main_option("sqlalchemy.url", settings.database_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


# Account Master shares the smarterp DB with procurement (and later, accounts).
# Each app tracks its own migrations in a separately-named version table so
# they don't trample one another's migration history.
VERSION_TABLE = "alembic_version_account_master"

# Schemas this app owns. Autogenerate ignores tables in other schemas
# (e.g. procurement's `public.proc_*`, payroll.*, survey.*) so it never
# tries to drop tables it doesn't manage.
OWNED_SCHEMAS = {"shared", "account_master"}


def include_object(object_, name, type_, reflected, compare_to):
    if type_ == "table":
        schema = getattr(object_, "schema", None)
        return schema in OWNED_SCHEMAS
    return True


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        version_table=VERSION_TABLE,
        include_object=include_object,
        include_schemas=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        version_table=VERSION_TABLE,
        include_object=include_object,
        include_schemas=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations():
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
