from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.models import Booking, StudioClass


def client_header(client_id: UUID) -> dict[str, str]:
    return {"X-Client-ID": str(client_id)}


def test_two_clients_compete_for_last_seat(
    client: TestClient, engine: Engine, scenario, application_name
):
    start = Barrier(2, timeout=10)
    endpoint = f"/classes/{scenario.upcoming_class}/bookings"

    def book(client_id: UUID):
        start.wait()
        return client.post(endpoint, headers=client_header(client_id))

    with ThreadPoolExecutor(max_workers=2) as workers:
        with engine.begin() as gate:
            # Hold the last seat's row until both requests reach PostgreSQL.
            gate.execute(
                select(StudioClass.id)
                .where(StudioClass.id == scenario.upcoming_class)
                .with_for_update()
            )
            futures = [
                workers.submit(book, client_id)
                for client_id in (scenario.first_client, scenario.second_client)
            ]
            with engine.connect().execution_options(
                isolation_level="AUTOCOMMIT"
            ) as observer:
                deadline = monotonic() + 10
                while True:
                    waiting_pids = (
                        observer.execute(
                            text("""
                        SELECT pid FROM pg_stat_activity
                        WHERE application_name = :name
                          AND wait_event_type = 'Lock'
                          AND query LIKE '%FOR UPDATE%'
                    """),
                            {"name": application_name},
                        )
                        .scalars()
                        .all()
                    )
                    if len(waiting_pids) == 2 or monotonic() >= deadline:
                        break
                    sleep(0.02)
            assert len(set(waiting_pids)) == 2, (
                "Expected two independent requests waiting on the row lock"
            )

        responses = [future.result(timeout=10) for future in futures]

    assert sorted(response.status_code for response in responses) == [201, 409]
    winner = next(
        response.json() for response in responses if response.status_code == 201
    )
    conflict = next(
        response.json() for response in responses if response.status_code == 409
    )
    assert conflict == {"detail": "Class is full"}
    with engine.connect() as connection:
        active_ids = connection.scalars(
            select(Booking.id).where(
                Booking.class_id == scenario.upcoming_class,
                Booking.status == "confirmed",
            )
        ).all()
    assert active_ids == [UUID(winner["id"])]


def test_repeat_booking_returns_existing_even_when_full(client: TestClient, scenario):
    headers = client_header(scenario.first_client)
    endpoint = f"/classes/{scenario.upcoming_class}/bookings"

    first = client.post(endpoint, headers=headers)
    repeated = client.post(endpoint, headers=headers)

    assert first.status_code == 201
    assert repeated.status_code == 200
    assert repeated.json() == first.json()
    assert client.get("/bookings", headers=headers).json() == [first.json()]
    assert (
        client.get(f"/classes/{scenario.upcoming_class}").json()["available_spots"] == 0
    )


def test_cancellation_frees_the_seat_for_another_client(client: TestClient, scenario):
    first_client = client_header(scenario.first_client)
    second_client = client_header(scenario.second_client)
    class_url = f"/classes/{scenario.upcoming_class}"

    created = client.post(f"{class_url}/bookings", headers=first_client)
    assert created.status_code == 201
    booking_url = f"/bookings/{created.json()['id']}"
    assert client.delete(booking_url, headers=second_client).status_code == 404
    assert client.get(class_url).json()["available_spots"] == 0

    cancelled = client.delete(booking_url, headers=first_client)
    assert cancelled.status_code == 200
    assert cancelled.json() == {**created.json(), "status": "cancelled"}
    assert client.get(class_url).json()["available_spots"] == 1
    assert client.get("/bookings", headers=first_client).json() == [cancelled.json()]

    rebooked = client.post(f"{class_url}/bookings", headers=second_client)
    assert rebooked.status_code == 201
    assert rebooked.json()["id"] != created.json()["id"]
    assert client.delete(booking_url, headers=first_client).json() == cancelled.json()
    assert client.get(class_url).json()["available_spots"] == 0


def test_client_can_book_again_after_cancelling(client: TestClient, scenario):
    headers = client_header(scenario.first_client)
    endpoint = f"/classes/{scenario.upcoming_class}/bookings"

    first = client.post(endpoint, headers=headers)
    assert first.status_code == 201
    assert (
        client.delete(f"/bookings/{first.json()['id']}", headers=headers).status_code
        == 200
    )

    new = client.post(endpoint, headers=headers)
    assert new.status_code == 201
    assert new.json()["id"] != first.json()["id"]
    history = client.get("/bookings", headers=headers).json()
    assert [row["status"] for row in history] == ["confirmed", "cancelled"]


def test_lists_upcoming_classes_and_rejects_booking_a_past_class(
    client: TestClient, scenario
):
    response = client.get("/classes")
    assert response.status_code == 200
    upcoming = {row["id"]: row for row in response.json()}
    studio_class = upcoming[str(scenario.upcoming_class)]
    assert str(scenario.past_class) not in upcoming
    assert studio_class["available_spots"] == studio_class["capacity"] == 1
    assert datetime.fromisoformat(studio_class["starts_at"]).utcoffset() is not None
    assert client.get(f"/classes/{scenario.upcoming_class}").json() == studio_class
    assert client.get(f"/classes/{uuid4()}").status_code == 404

    response = client.post(
        f"/classes/{scenario.past_class}/bookings",
        headers=client_header(scenario.first_client),
    )
    assert response.status_code == 409
    assert response.json() == {"detail": "Class has already started"}


def test_database_rejects_duplicate_confirmed_bookings(engine: Engine, scenario):
    values = {"class_id": scenario.upcoming_class, "client_id": scenario.first_client}
    with engine.begin() as connection:
        connection.execute(insert(Booking).values(**values, status="confirmed"))
        connection.execute(insert(Booking).values(**values, status="cancelled"))

    with pytest.raises(IntegrityError) as error, engine.begin() as connection:
        connection.execute(insert(Booking).values(**values, status="confirmed"))
    assert error.value.orig.diag.constraint_name == "uq_bookings_confirmed_class_client"
