"""Non-PO ledgers (X2003001 / L2001003): GL validation, entry-type labels, balances, pagination
with the opening row. Pure unit tests, no database."""
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.master.ledger.non_po_service import (
    EXPENSE_LEDGER,
    LIABILITY_LEDGER,
    approved_by_label,
    data_completeness,
    page_window,
    split_balance,
    validate_gl_format,
)


@pytest.mark.parametrize("ledger, code", [
    (EXPENSE_LEDGER, "X2003"), (EXPENSE_LEDGER, "X2002002001"), (EXPENSE_LEDGER, "X20030011"),
    (LIABILITY_LEDGER, "L2001"), (LIABILITY_LEDGER, "L2001001"), (LIABILITY_LEDGER, "L2001002"),
])
def test_invalid_codes_are_400(ledger, code):
    with pytest.raises(HTTPException) as exc:
        validate_gl_format(ledger, code)
    assert exc.value.status_code == 400 and exc.value.detail["code"] == "INVALID_GL_CODE"


def test_folder_code_message_says_folder():
    with pytest.raises(HTTPException) as exc:
        validate_gl_format(EXPENSE_LEDGER, "X2003")
    assert "folder" in exc.value.detail["message"]


def test_valid_codes_are_normalised():
    assert validate_gl_format(EXPENSE_LEDGER, " x2003001 ") == "X2003001"
    assert validate_gl_format(EXPENSE_LEDGER, "X2003002") == "X2003002"
    assert validate_gl_format(LIABILITY_LEDGER, "L2001003") == "L2001003"


def test_entry_type_labels():
    assert EXPENSE_LEDGER.entry_type("DR", False) == "Expense Voucher"
    assert EXPENSE_LEDGER.entry_type("CR", False) == "Reversal"
    assert EXPENSE_LEDGER.entry_type("DR", True) == "Reversal"
    assert LIABILITY_LEDGER.entry_type("CR", False) == "Voucher Accrued"
    assert LIABILITY_LEDGER.entry_type("DR", False) == "Payment"
    assert LIABILITY_LEDGER.entry_type("DR", True) == "Reversal"


def test_split_balance_uses_normal_side():
    assert split_balance(EXPENSE_LEDGER, Decimal("100")) == (Decimal("100.00"), "DR")
    assert split_balance(EXPENSE_LEDGER, Decimal("-5")) == (Decimal("5.00"), "CR")
    assert split_balance(LIABILITY_LEDGER, Decimal("45500")) == (Decimal("45500.00"), "CR")
    assert split_balance(LIABILITY_LEDGER, Decimal("-1")) == (Decimal("1.00"), "DR")


def test_approved_by_prefers_posting_am_then_journal_user():
    assert approved_by_label("Deepak Sharma", "X", "ACCOUNT_EXECUTIVE", None) == "Deepak Sharma (AM)"
    assert approved_by_label(None, "Ankit Verma", "ACCOUNT_EXECUTIVE", None) == "Ankit Verma (AE)"
    assert approved_by_label(None, "Ravi", "FINANCE_HEAD", None) == "Ravi (Finance Head)"
    assert approved_by_label(None, None, None, "abc") == "abc"
    assert approved_by_label(None, None, None, None) is None


def _row(**kw):
    base = dict(claim_no="NPO-2026-W-000001", cost_center="BR120", site="S", site_state="Maharashtra",
                billable=False, beneficiary="B", expense_type="T")
    base.update(kw)
    return SimpleNamespace(**base)


def test_data_completeness():
    assert data_completeness(EXPENSE_LEDGER, _row()) == "FULL"
    assert data_completeness(EXPENSE_LEDGER, _row(expense_type=None)) == "PARTIAL"
    assert data_completeness(LIABILITY_LEDGER, _row(expense_type=None)) == "FULL"
    assert data_completeness(LIABILITY_LEDGER, _row(site_state=None)) == "PARTIAL"
    assert data_completeness(LIABILITY_LEDGER, _row(claim_no=None)) == "PARTIAL"


def test_page_window_without_opening():
    assert page_window(10, 2, 4, None) == (4, 4, False)


def test_page_window_opening_first():
    assert page_window(5, 1, 3, True) == (0, 2, True)    # opening + postings 0..1
    assert page_window(5, 2, 3, True) == (2, 3, False)   # postings 2..4


def test_page_window_opening_last():
    assert page_window(5, 1, 3, False) == (0, 3, False)
    assert page_window(5, 2, 3, False) == (3, 3, True)   # postings 3..4 + opening
    assert page_window(6, 3, 3, False) == (6, 3, True)   # opening alone on its own page
