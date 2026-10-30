"""/ledger/expense/internal/{gl_code}: which GL codes it serves and where it routes them.

EP 21 (Branch Conveyance, X2001003) has its own /expense/conveyance/* endpoints; the
internal-expense URL serves the same data for that code, the way it already does for
Branch Office Rent (EP 22). Pure unit tests: the ledger builders are monkeypatched.
"""
import asyncio
from datetime import date

import pytest
from fastapi import HTTPException

from app.master.ledger import service


def run(coro):
    return asyncio.run(coro)


def test_conveyance_code_uses_ep21_header(monkeypatch):
    async def fake_header(db):
        return 'ep21-header'

    monkeypatch.setattr(service, 'get_conveyance_expense_header', fake_header)
    assert run(service.get_internal_expense_header(None, gl_code='X2001003')) == 'ep21-header'


def test_conveyance_code_uses_ep21_entries(monkeypatch):
    seen = {}

    async def fake_entries(db, **kwargs):
        seen.update(kwargs)
        return 'ep21-entries'

    monkeypatch.setattr(service, 'get_conveyance_expense_entries', fake_entries)
    out = run(service.get_internal_expense_entries(
        None, gl_code='X2001003', page=2, limit=10, search='EMP004',
        from_date=date(2026, 4, 1), to_date=date(2026, 10, 30), cost_center='CC1', status_filter='Posted',
    ))
    assert out == 'ep21-entries'
    assert seen == {
        'page': 2, 'limit': 10, 'from_date': date(2026, 4, 1), 'to_date': date(2026, 10, 30),
        'entry_type_filter': None, 'cost_center': 'CC1', 'employee': 'EMP004', 'status_filter': 'Posted',
    }


def test_conveyance_code_uses_ep21_footer(monkeypatch):
    async def fake_footer(db, **kwargs):
        assert kwargs['cost_center'] == 'CC1' and kwargs['employee'] is None
        return 'ep21-footer'

    monkeypatch.setattr(service, 'get_conveyance_expense_footer', fake_footer)
    assert run(service.get_internal_expense_footer(None, gl_code='X2001003', cost_center='CC1')) == 'ep21-footer'


def test_unsupported_code_lists_every_served_code():
    with pytest.raises(HTTPException) as exc:
        run(service._resolve_internal_expense_account(None, 'X9999999'))
    detail = exc.value.detail
    assert exc.value.status_code == 400 and detail['code'] == 'UNSUPPORTED_GL_CODE'
    assert detail['supportedCodes'] == [
        'X1001002001', 'X1001002002', 'X1001002003', 'X1001003001', 'X2001002002', 'X2001003',
    ]
    assert 'X2001003' in detail['message']
