"""Next employee code is based on the numeric maximum of EMP<digits> codes."""
import asyncio

from sqlalchemy.dialects import postgresql

from app.master.employees import service


class _Result:
    def __init__(self, value):
        self.value = value

    def scalar(self):
        return self.value


class _Session:
    def __init__(self, value):
        self.value, self.sql = value, None

    async def execute(self, stmt):
        self.sql = str(stmt.compile(dialect=postgresql.dialect()))
        return _Result(self.value)


def test_next_code_uses_numeric_max():
    db = _Session(1004)   # e.g. EMP1003, EMP0001004, EMP022 present: numeric max is 1004
    assert asyncio.run(service._next_employee_code(db)) == 'EMP0001005'
    assert 'CAST(substr(' in db.sql and 'AS BIGINT' in db.sql
    assert '~' in db.sql      # only EMP<digits> codes take part


def test_first_code():
    assert asyncio.run(service._next_employee_code(_Session(None))) == 'EMP0000001'
