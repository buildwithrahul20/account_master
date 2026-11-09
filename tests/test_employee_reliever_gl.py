"""/ledger/employee-reliever/{gl_code}: only LIABILITY accounts are accepted, and the
reliever expense code X2002002001 is pointed at its own /expense/reliever/* ledger.
Pure unit tests: the account lookup uses a fake session.
"""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.master.ledger import service


class _Result:
    def __init__(self, account):
        self._account = account

    def scalar_one_or_none(self):
        return self._account


class _Session:
    def __init__(self, account):
        self._account = account

    async def execute(self, stmt):
        return _Result(self._account)


def _resolve(gl_code, nature):
    account = SimpleNamespace(gl_code=gl_code, is_leaf=True, nature=nature)
    return asyncio.run(service._resolve_employee_reliever_account(_Session(account), gl_code))


def test_liability_code_is_accepted():
    assert _resolve('L2001002', 'LIABILITY').gl_code == 'L2001002'


def test_reliever_expense_code_points_to_expense_ledger():
    with pytest.raises(HTTPException) as exc:
        _resolve('X2002002001', 'EXPENSE')
    detail = exc.value.detail
    assert exc.value.status_code == 422 and detail['code'] == 'GL_NOT_LIABILITY'
    assert detail['useEndpoint'] == '/api/v1/account-master/ledger/expense/reliever/header'
    assert '/api/v1/account-master/ledger/expense/reliever' in detail['message']


def test_other_non_liability_code_has_no_hint():
    with pytest.raises(HTTPException) as exc:
        _resolve('X2001003', 'EXPENSE')
    assert exc.value.detail['code'] == 'GL_NOT_LIABILITY'
    assert 'useEndpoint' not in exc.value.detail


@pytest.mark.parametrize('voucher_type,label', [
    ('EXPENSE_VOUCHER', 'Expense'), ('JOURNAL_VOUCHER', 'Journal'), ('PAYMENT_VOUCHER', 'Payment'), (None, 'Journal'),
])
def test_reliever_expense_type_label(voucher_type, label):
    assert service._reliever_expense_voucher_type_display(voucher_type) == label
