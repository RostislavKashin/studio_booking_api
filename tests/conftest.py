import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete, insert
from sqlalchemy.engine import Engine, make_url

from app.main import app
from app.models import Booking, Client, StudioClass


@dataclass(frozen=True)
class Scenario:
    first_client: UUID
    second_client: UUID
    upcoming_class: UUID
    past_class: UUID


@pytest.fixture(scope="session")
def application_name() -> Iterator[str]:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url or make_url(url).drivername != "postgresql+psycopg":
        raise pytest.UsageError(
            "Set TEST_DATABASE_URL to a separate PostgreSQL test database"
        )

    name = f"studio_booking_test_{uuid4().hex}"
    test_url = make_url(url).update_query_dict({"application_name": name})
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("DATABASE_URL", test_url.render_as_string(hide_password=False))
        command.upgrade(
            Config(Path(__file__).resolve().parents[1] / "alembic.ini"), "head"
        )
        yield name


@pytest.fixture
def client(application_name: str) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


@pytest.fixture
def engine(client: TestClient) -> Engine:
    return app.state.engine


@pytest.fixture
def scenario(engine: Engine) -> Iterator[Scenario]:
    scenario = Scenario(uuid4(), uuid4(), uuid4(), uuid4())
    now = datetime.now(UTC)
    with engine.begin() as connection:
        connection.execute(
            insert(Client),
            [
                {"id": scenario.first_client, "name": "Тая Тестова"},
                {"id": scenario.second_client, "name": "Ян Тестов"},
            ],
        )
        connection.execute(
            insert(StudioClass),
            [
                {
                    "id": scenario.upcoming_class,
                    "title": "Пилатес, одно место",
                    "starts_at": now + timedelta(days=1),
                    "capacity": 1,
                },
                {
                    "id": scenario.past_class,
                    "title": "Прошедшее занятие",
                    "starts_at": now - timedelta(days=1),
                    "capacity": 2,
                },
            ],
        )

    yield scenario

    class_ids = [scenario.upcoming_class, scenario.past_class]
    with engine.begin() as connection:
        connection.execute(delete(Booking).where(Booking.class_id.in_(class_ids)))
        connection.execute(delete(StudioClass).where(StudioClass.id.in_(class_ids)))
        connection.execute(
            delete(Client).where(
                Client.id.in_([scenario.first_client, scenario.second_client])
            )
        )
