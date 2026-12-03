"""Банківський рахунок з історією успішних операцій."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

Amount = Decimal | int | float
Operation = Literal["deposit", "withdraw", "transfer_out", "transfer_in"]


@dataclass(frozen=True)
class Transaction:
    operation: Operation
    amount: Decimal
    balance: Decimal
    counterparty: str | None = None


class BankAccount:
    """Зберігає баланс у Decimal і повертає копію історії."""

    def __init__(self, owner: str, initial_balance: Amount = 0) -> None:
        if not isinstance(owner, str) or not owner.strip():
            raise ValueError("Owner is required")
        self.owner = owner.strip()
        self._balance = self._valid_amount(initial_balance, allow_zero=True)
        self._history: list[Transaction] = []

    @staticmethod
    def _valid_amount(amount: Amount, *, allow_zero: bool = False) -> Decimal:
        if isinstance(amount, bool) or not isinstance(amount, (Decimal, int, float)):
            raise ValueError("Amount must be numeric")
        value = Decimal(str(amount))
        if not value.is_finite() or value < 0 or (value == 0 and not allow_zero):
            raise ValueError("Invalid amount")
        return value

    def deposit(self, amount: Amount) -> None:
        value = self._valid_amount(amount)
        self._record("deposit", value, self._balance + value)

    def withdraw(self, amount: Amount) -> None:
        value = self._valid_amount(amount)
        if value > self._balance:
            raise ValueError("Insufficient funds")
        self._record("withdraw", value, self._balance - value)

    def transfer(self, another_account: BankAccount, amount: Amount) -> None:
        if not isinstance(another_account, BankAccount) or another_account is self:
            raise ValueError("A different bank account is required")
        value = self._valid_amount(amount)
        if value > self._balance:
            raise ValueError("Insufficient funds")
        outgoing_balance = self._balance - value
        incoming_balance = another_account._balance + value
        self._record("transfer_out", value, outgoing_balance, another_account.owner)
        another_account._record("transfer_in", value, incoming_balance, self.owner)

    def _record(
        self, operation: Operation, amount: Decimal, balance: Decimal, owner: str | None = None
    ) -> None:
        self._balance = balance
        self._history.append(Transaction(operation, amount, balance, owner))

    def get_balance(self) -> Decimal:
        return self._balance

    def get_transaction_history(self) -> list[Transaction]:
        return self._history.copy()
