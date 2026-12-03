"""Бронювання з відновленням місць і захистом від повторної оплати."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from enum import StrEnum
from threading import RLock
from typing import Protocol


@dataclass(frozen=True)
class User:
    id: int
    email: str


@dataclass(frozen=True)
class Ticket:
    id: int
    price: Decimal
    seats: int


class BookingStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    PAYMENT_UNKNOWN = "payment_unknown"


@dataclass(frozen=True)
class Booking:
    user_id: int
    ticket_id: int
    status: BookingStatus
    email_sent: bool = False


class PaymentGateway(Protocol):
    def process_payment(self, amount: Decimal) -> bool:
        """Повертає False при відмові. ConnectionError означає, що запит не надіслано."""
        ...


class EmailService(Protocol):
    def send_confirmation(self, email: str) -> None: ...


class BookingInventory:
    def __init__(self, tickets: Mapping[int, Ticket]) -> None:
        self._tickets = dict(tickets)
        self._bookings: dict[tuple[int, int], Booking] = {}

    def available_seats(self, ticket_id: int) -> int:
        return self._tickets[ticket_id].seats

    def available_tickets(self) -> tuple[Ticket, ...]:
        return tuple(ticket for ticket in self._tickets.values() if ticket.seats > 0)

    def _reserve(self, key: tuple[int, int]) -> Booking | None:
        previous = self._bookings.get(key)
        if previous is not None and previous.status is not BookingStatus.CANCELLED:
            return previous
        ticket = self._tickets[key[1]]
        if ticket.seats <= 0:
            raise ValueError("No seats available")
        self._tickets[ticket.id] = replace(ticket, seats=ticket.seats - 1)
        self._bookings[key] = Booking(*key, BookingStatus.PENDING)
        return None

    def _finish(
        self, key: tuple[int, int], status: BookingStatus, email_sent: bool = False
    ) -> Booking:
        if status in (BookingStatus.CANCELLED, BookingStatus.PAYMENT_UNKNOWN):
            ticket = self._tickets[key[1]]
            self._tickets[ticket.id] = replace(ticket, seats=ticket.seats + 1)
        booking = Booking(*key, status, email_sent)
        self._bookings[key] = booking
        return booking


class TicketService(BookingInventory):
    def __init__(
        self, tickets: Mapping[int, Ticket], payment: PaymentGateway, email: EmailService
    ) -> None:
        super().__init__(tickets)
        self._payment = payment
        self._email = email
        self._lock = RLock()

    def book_ticket(self, user: User, ticket_id: int) -> Booking:
        key = (user.id, ticket_id)
        with self._lock:
            previous = self._reserve(key)
            if previous is not None:
                return previous
            try:
                paid = self._payment.process_payment(self._tickets[ticket_id].price)
            except ConnectionError:
                return self._finish(key, BookingStatus.CANCELLED)
            except Exception:
                return self._finish(key, BookingStatus.PAYMENT_UNKNOWN)
            if not paid:
                return self._finish(key, BookingStatus.CANCELLED)
            try:
                self._email.send_confirmation(user.email)
            except Exception:
                return self._finish(key, BookingStatus.CONFIRMED)
            return self._finish(key, BookingStatus.CONFIRMED, email_sent=True)


class AsyncTicketService(BookingInventory):
    def __init__(
        self,
        tickets: Mapping[int, Ticket],
        process_payment: Callable[[Decimal], Awaitable[bool]],
        send_confirmation: Callable[[str], Awaitable[None]],
    ) -> None:
        super().__init__(tickets)
        self._process_payment = process_payment
        self._send_confirmation = send_confirmation
        self._lock = asyncio.Lock()

    async def book_ticket(self, user: User, ticket_id: int) -> Booking:
        key = (user.id, ticket_id)
        async with self._lock:
            previous = self._reserve(key)
            if previous is not None:
                return previous
            try:
                paid = await self._process_payment(self._tickets[ticket_id].price)
            except asyncio.CancelledError:
                self._finish(key, BookingStatus.PAYMENT_UNKNOWN)
                raise
            except ConnectionError:
                return self._finish(key, BookingStatus.CANCELLED)
            except Exception:
                return self._finish(key, BookingStatus.PAYMENT_UNKNOWN)
            if not paid:
                return self._finish(key, BookingStatus.CANCELLED)
            self._finish(key, BookingStatus.CONFIRMED)
            try:
                await self._send_confirmation(user.email)
            except Exception:
                return self._bookings[key]
            return self._finish(key, BookingStatus.CONFIRMED, email_sent=True)
