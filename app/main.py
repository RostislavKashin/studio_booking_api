from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app import booking
from app.database import get_session, make_engine
from app.models import Booking, BookingStatus, StudioClass
from app.schemas import BookingView, ClassView, ErrorView


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = make_engine()
    app.state.engine = engine
    try:
        yield
    finally:
        engine.dispose()


app = FastAPI(
    title="Studio Booking API",
    description="Бронирование групповых занятий фитнес-студии. Заголовок X-Client-ID задаёт демоклиента.",
    version="1.0.0",
    lifespan=lifespan,
)

Database = Annotated[Session, Depends(get_session)]
DemoClient = Annotated[
    UUID, Header(alias="X-Client-ID", description="UUID вымышленного клиента")
]


def class_availability() -> Select:
    confirmed = (
        select(func.count(Booking.id))
        .where(
            Booking.class_id == StudioClass.id,
            Booking.status == BookingStatus.CONFIRMED,
        )
        .scalar_subquery()
    )
    return select(
        StudioClass.id,
        StudioClass.title,
        StudioClass.starts_at,
        StudioClass.capacity,
        (StudioClass.capacity - confirmed).label("available_spots"),
    )


@app.get("/classes", tags=["Занятия"], summary="Список предстоящих занятий")
def list_classes(session: Database) -> list[ClassView]:
    statement = (
        class_availability()
        .where(StudioClass.starts_at > func.now())
        .order_by(StudioClass.starts_at, StudioClass.id)
    )
    return [
        ClassView.model_validate(row) for row in session.execute(statement).mappings()
    ]


@app.get(
    "/classes/{class_id}",
    tags=["Занятия"],
    summary="Карточка занятия",
    responses={404: {"model": ErrorView, "description": "Занятие не найдено"}},
)
def get_class(class_id: UUID, session: Database) -> ClassView:
    row = (
        session.execute(class_availability().where(StudioClass.id == class_id))
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, "Class not found")
    return ClassView.model_validate(row)


@app.post(
    "/classes/{class_id}/bookings",
    tags=["Бронирования"],
    summary="Забронировать место",
    status_code=201,
    response_description="Создана подтверждённая бронь",
    responses={
        200: {
            "model": BookingView,
            "description": "Возвращена существующая подтверждённая бронь",
        },
        404: {"model": ErrorView, "description": "Клиент или занятие не найдены"},
        409: {
            "model": ErrorView,
            "description": "Места закончились или занятие уже началось",
        },
    },
)
def create_booking(
    class_id: UUID, client_id: DemoClient, session: Database, response: Response
) -> BookingView:
    reservation, created = booking.create_booking(session, class_id, client_id)
    if not created:
        response.status_code = 200
    return BookingView.model_validate(reservation)


@app.get(
    "/bookings",
    tags=["Бронирования"],
    summary="История бронирований клиента",
    responses={404: {"model": ErrorView, "description": "Клиент не найден"}},
)
def list_bookings(client_id: DemoClient, session: Database) -> list[BookingView]:
    booking.require_client(session, client_id)
    statement = (
        select(Booking)
        .where(Booking.client_id == client_id)
        .order_by(Booking.created_at.desc(), Booking.id)
    )
    return [BookingView.model_validate(row) for row in session.scalars(statement)]


@app.delete(
    "/bookings/{booking_id}",
    tags=["Бронирования"],
    summary="Отменить бронь",
    response_description="Бронь имеет статус cancelled, в том числе при повторной отмене",
    responses={
        404: {
            "model": ErrorView,
            "description": "Клиент не найден или у него нет такой брони",
        }
    },
)
def cancel_booking(
    booking_id: UUID, client_id: DemoClient, session: Database
) -> BookingView:
    return BookingView.model_validate(
        booking.cancel_booking(session, booking_id, client_id)
    )
