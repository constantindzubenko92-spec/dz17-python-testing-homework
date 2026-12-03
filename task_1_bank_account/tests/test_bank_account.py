"""Модульні тести з аналізом граничних значень."""

from decimal import Decimal
from typing import Any

import pytest

from ..app.bank_account import Amount, BankAccount, Transaction

CENT = Decimal("0.01")


@pytest.fixture
def account() -> BankAccount:
    account = BankAccount("Олена")
    account.deposit(100)
    return account


@pytest.mark.parametrize("owner", ["", "  ", None, 42])
def test_owner_is_required(owner: Any) -> None:
    with pytest.raises(ValueError, match="Owner"):
        BankAccount(owner)


@pytest.mark.parametrize("amount", [-CENT, Decimal("NaN"), float("inf"), True])
def test_invalid_opening_balance(amount: Amount) -> None:
    with pytest.raises(ValueError):
        BankAccount("Олена", amount)


@pytest.mark.parametrize("amount", [0, CENT, 100])
def test_valid_opening_balance(amount: Amount) -> None:
    account = BankAccount(" Олена ", amount)
    assert account.owner == "Олена"
    assert account.get_balance() == amount
    assert account.get_transaction_history() == []


@pytest.mark.parametrize("amount", [CENT, 10])
def test_deposit_records_new_balance(account: BankAccount, amount: Amount) -> None:
    account.deposit(amount)
    assert account.get_balance() == 100 + amount
    assert account.get_transaction_history()[-1] == Transaction(
        "deposit", Decimal(str(amount)), 100 + amount
    )


@pytest.mark.parametrize("amount", [0, -CENT, Decimal("NaN")])
def test_invalid_deposit_preserves_state(account: BankAccount, amount: Amount) -> None:
    before = account.get_transaction_history()
    with pytest.raises(ValueError):
        account.deposit(amount)
    assert account.get_balance() == 100
    assert account.get_transaction_history() == before


@pytest.mark.parametrize("amount", [CENT, Decimal("99.99"), 100])
def test_withdrawal_at_and_below_balance(account: BankAccount, amount: Amount) -> None:
    account.withdraw(amount)
    assert account.get_balance() == 100 - amount
    assert account.get_transaction_history()[-1] == Transaction(
        "withdraw", Decimal(str(amount)), 100 - amount
    )


@pytest.mark.parametrize("amount", [-CENT, 0, Decimal("100.01")])
def test_invalid_withdrawal_preserves_state(account: BankAccount, amount: Amount) -> None:
    before = account.get_transaction_history()
    with pytest.raises(ValueError):
        account.withdraw(amount)
    assert account.get_balance() == 100
    assert account.get_transaction_history() == before


@pytest.mark.parametrize("amount", [CENT, Decimal("99.99"), 100])
def test_transfer_updates_both_accounts(account: BankAccount, amount: Amount) -> None:
    recipient = BankAccount("Іван", 10)
    account.transfer(recipient, amount)
    assert account.get_balance() == 100 - amount
    assert recipient.get_balance() == 10 + amount
    assert account.get_transaction_history()[-1] == Transaction(
        "transfer_out", Decimal(str(amount)), 100 - amount, "Іван"
    )
    assert recipient.get_transaction_history() == [
        Transaction("transfer_in", Decimal(str(amount)), 10 + amount, "Олена")
    ]


@pytest.mark.parametrize("amount", [-CENT, 0, Decimal("100.01")])
def test_invalid_transfer_preserves_both_accounts(account: BankAccount, amount: Amount) -> None:
    recipient = BankAccount("Іван", 10)
    before = account.get_transaction_history()
    with pytest.raises(ValueError):
        account.transfer(recipient, amount)
    assert account.get_balance() == 100
    assert recipient.get_balance() == 10
    assert account.get_transaction_history() == before
    assert recipient.get_transaction_history() == []


@pytest.mark.parametrize("target", ["self", "missing"])
def test_invalid_recipient(account: BankAccount, target: str) -> None:
    before = account.get_transaction_history()
    recipient: Any = account if target == "self" else None
    with pytest.raises(ValueError, match="different"):
        account.transfer(recipient, 10)
    assert account.get_balance() == 100
    assert account.get_transaction_history() == before


def test_history_is_chronological_and_is_a_copy(account: BankAccount) -> None:
    account.deposit(0.1)
    account.withdraw(0.2)
    history = account.get_transaction_history()
    assert [entry.operation for entry in history] == ["deposit", "deposit", "withdraw"]
    assert account.get_balance() == Decimal("99.9")
    history.clear()
    assert len(account.get_transaction_history()) == 3
