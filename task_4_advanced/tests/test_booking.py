"""Специфікація бронювання, написана перед реалізацією."""

import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest

from ..app.booking import (
    AsyncTicketService,
    Booking,
    BookingStatus,
    EmailService,
    PaymentGateway,
    Ticket,
    TicketService,
    User,
)

USER = User(1, "student@example.com")
AMOUNT = Decimal("25.00")
Services = tuple[TicketService, MagicMock, Mock]


@pytest.fixture
def services() -> Services:
    payment = MagicMock(spec=PaymentGateway)
    payment.process_payment.return_value = True
    email = Mock(spec=EmailService)
    service = TicketService({1: Ticket(1, AMOUNT, 2), 2: Ticket(2, AMOUNT, 0)}, payment, email)
    return service, payment, email


def test_success(services: Services) -> None:
    service, payment, email = services
    booking = service.book_ticket(USER, 1)
    assert booking.status is BookingStatus.CONFIRMED
    assert booking.email_sent
    assert service.available_seats(1) == 1
    payment.process_payment.assert_called_once_with(AMOUNT)
    email.send_confirmation.assert_called_once_with(USER.email)


def test_lists_only_available_tickets(services: Services) -> None:
    service, _, _ = services
    assert service.available_tickets() == (Ticket(1, AMOUNT, 2),)


@pytest.mark.parametrize("ticket_id,error", [(2, ValueError), (999, KeyError)])
def test_unavailable(services: Services, ticket_id: int, error: type[Exception]) -> None:
    service, payment, email = services
    with pytest.raises(error):
        service.book_ticket(USER, ticket_id)
    payment.process_payment.assert_not_called()
    email.send_confirmation.assert_not_called()


@pytest.mark.parametrize("result", [False, ConnectionError("payment API unavailable")])
def test_cancel_restores_stock(services: Services, result: bool | Exception) -> None:
    service, payment, email = services
    payment.process_payment.side_effect = [result]
    booking = service.book_ticket(USER, 1)
    assert booking.status is BookingStatus.CANCELLED
    assert service.available_seats(1) == 2
    email.send_confirmation.assert_not_called()


def test_retry_after_explicit_decline(services: Services) -> None:
    service, payment, email = services
    payment.process_payment.side_effect = [False, True]
    first = service.book_ticket(USER, 1)
    second = service.book_ticket(USER, 1)
    assert first.status is BookingStatus.CANCELLED
    assert second.status is BookingStatus.CONFIRMED
    assert payment.process_payment.call_count == 2
    assert service.available_seats(1) == 1
    email.send_confirmation.assert_called_once_with(USER.email)


def test_timeout_blocks_duplicate_charge(services: Services) -> None:
    service, payment, email = services
    payment.process_payment.side_effect = TimeoutError
    first = service.book_ticket(USER, 1)
    assert first.status is BookingStatus.PAYMENT_UNKNOWN
    assert service.available_seats(1) == 2
    assert service.book_ticket(USER, 1) is first
    payment.process_payment.assert_called_once_with(AMOUNT)
    email.send_confirmation.assert_not_called()


def test_repeated_booking_does_not_charge_again(services: Services) -> None:
    service, payment, email = services
    first = service.book_ticket(USER, 1)
    assert service.book_ticket(USER, 1) is first
    payment.process_payment.assert_called_once_with(AMOUNT)
    email.send_confirmation.assert_called_once_with(USER.email)
    assert service.available_seats(1) == 1


def test_email_api_failure_keeps_paid_booking(services: Services) -> None:
    service, payment, email = services
    with patch.object(email, "send_confirmation", side_effect=ConnectionError) as send:
        first = service.book_ticket(USER, 1)
        assert service.book_ticket(USER, 1) is first
    assert first.status is BookingStatus.CONFIRMED
    assert first.email_sent is False
    send.assert_called_once_with(USER.email)
    payment.process_payment.assert_called_once_with(AMOUNT)
    assert service.available_seats(1) == 1


def test_last_seat_can_be_booked_only_once(services: Services) -> None:
    service, _, _ = services
    service.book_ticket(USER, 1)
    service.book_ticket(User(2, "second@example.com"), 1)
    assert service.available_seats(1) == 0
    with pytest.raises(ValueError):
        service.book_ticket(User(3, "third@example.com"), 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("paid", [True, False])
async def test_async_booking(paid: bool) -> None:
    payment = AsyncMock(return_value=paid)
    email = AsyncMock()
    service = AsyncTicketService({1: Ticket(1, AMOUNT, 1)}, payment, email)
    booking = await service.book_ticket(USER, 1)
    payment.assert_awaited_once_with(AMOUNT)
    if paid:
        assert booking.status is BookingStatus.CONFIRMED
        assert service.available_seats(1) == 0
        email.assert_awaited_once_with(USER.email)
    else:
        assert booking.status is BookingStatus.CANCELLED
        assert service.available_seats(1) == 1
        email.assert_not_awaited()


@pytest.mark.asyncio
async def test_async_concurrent_requests_charge_once() -> None:
    payment_started = asyncio.Event()
    retry_started = asyncio.Event()
    finish_payment = asyncio.Event()

    async def authorize(_: Decimal) -> bool:
        payment_started.set()
        await finish_payment.wait()
        return True

    payment = AsyncMock(side_effect=authorize)
    email = AsyncMock(side_effect=ConnectionError)
    service = AsyncTicketService({1: Ticket(1, AMOUNT, 1)}, payment, email)

    async def retry() -> Booking:
        retry_started.set()
        return await service.book_ticket(USER, 1)

    initial = asyncio.create_task(service.book_ticket(USER, 1))
    await asyncio.wait_for(payment_started.wait(), timeout=2)
    duplicate = asyncio.create_task(retry())
    await asyncio.wait_for(retry_started.wait(), timeout=2)
    finish_payment.set()
    first, second = await asyncio.wait_for(asyncio.gather(initial, duplicate), timeout=2)
    assert first is second
    assert not first.email_sent
    payment.assert_awaited_once_with(AMOUNT)
    email.assert_awaited_once_with(USER.email)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error,status",
    [(TimeoutError, BookingStatus.PAYMENT_UNKNOWN), (ConnectionError, BookingStatus.CANCELLED)],
)
async def test_async_payment_api_failure(error: type[Exception], status: BookingStatus) -> None:
    payment = AsyncMock(side_effect=error)
    email = AsyncMock()
    service = AsyncTicketService({1: Ticket(1, AMOUNT, 1)}, payment, email)
    booking = await service.book_ticket(USER, 1)
    assert booking.status is status
    assert service.available_seats(1) == 1
    email.assert_not_awaited()


@pytest.mark.asyncio
async def test_async_payment_cancellation_restores_seat_and_blocks_retry() -> None:
    payment = AsyncMock(side_effect=asyncio.CancelledError)
    email = AsyncMock()
    service = AsyncTicketService({1: Ticket(1, AMOUNT, 1)}, payment, email)
    with pytest.raises(asyncio.CancelledError):
        await service.book_ticket(USER, 1)
    assert service.available_seats(1) == 1
    assert (await service.book_ticket(USER, 1)).status is BookingStatus.PAYMENT_UNKNOWN
    payment.assert_awaited_once_with(AMOUNT)
    email.assert_not_awaited()
