from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Booking, BookingStatus, Client, StudioClass


def require_client(session: Session, client_id: UUID) -> None:
    if session.get(Client, client_id) is None:
        raise HTTPException(404, "Client not found")


def lock_class(session: Session, class_id: UUID) -> StudioClass:
    studio_class = session.scalar(
        select(StudioClass).where(StudioClass.id == class_id).with_for_update()
    )
    if studio_class is None:
        raise HTTPException(404, "Class not found")
    return studio_class


def create_booking(
    session: Session, class_id: UUID, client_id: UUID
) -> tuple[Booking, bool]:
    with session.begin():
        require_client(session, client_id)
        studio_class = lock_class(session, class_id)

        confirmed_for_class = select(Booking).where(
            Booking.class_id == class_id,
            Booking.status == BookingStatus.CONFIRMED,
        )
        existing = session.scalar(
            confirmed_for_class.where(Booking.client_id == client_id)
        )
        if existing is not None:
            return existing, False

        if studio_class.starts_at <= datetime.now(UTC):
            raise HTTPException(409, "Class has already started")

        confirmed_count = session.scalar(
            confirmed_for_class.with_only_columns(func.count(Booking.id))
        )
        if confirmed_count >= studio_class.capacity:
            raise HTTPException(409, "Class is full")

        booking = Booking(
            class_id=class_id, client_id=client_id, status=BookingStatus.CONFIRMED
        )
        session.add(booking)
        session.flush()
        return booking, True


def cancel_booking(session: Session, booking_id: UUID, client_id: UUID) -> Booking:
    with session.begin():
        require_client(session, client_id)
        owned_booking = select(Booking).where(
            Booking.id == booking_id,
            Booking.client_id == client_id,
        )
        # Find the parent ID without locking the booking first.
        class_id = session.scalar(owned_booking.with_only_columns(Booking.class_id))
        if class_id is None:
            raise HTTPException(404, "Booking not found")

        lock_class(session, class_id)
        booking = session.scalar(owned_booking.with_for_update())
        if booking is None:
            raise HTTPException(404, "Booking not found")

        booking.status = BookingStatus.CANCELLED
        return booking
