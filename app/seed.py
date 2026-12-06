from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert

from app.database import make_engine
from app.models import Client, StudioClass

CLIENTS = (
    (UUID("10000000-0000-4000-8000-000000000001"), "Мира Ветрова"),
    (UUID("10000000-0000-4000-8000-000000000002"), "Лев Озёрный"),
)
CLASSES = (
    (UUID("20000000-0000-4000-8000-000000000001"), "Пилатес", 1),
    (UUID("20000000-0000-4000-8000-000000000002"), "Растяжка", 6),
    (UUID("20000000-0000-4000-8000-000000000003"), "Функциональная тренировка", 8),
)


def main() -> None:
    engine = make_engine()
    start = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    try:
        with engine.begin() as connection:
            connection.execute(
                insert(Client)
                .values(
                    [{"id": client_id, "name": name} for client_id, name in CLIENTS]
                )
                .on_conflict_do_nothing(index_elements=[Client.id])
            )
            connection.execute(
                insert(StudioClass)
                .values(
                    [
                        {
                            "id": class_id,
                            "title": title,
                            "starts_at": start + timedelta(days=day),
                            "capacity": capacity,
                        }
                        for day, (class_id, title, capacity) in enumerate(
                            CLASSES, start=1
                        )
                    ]
                )
                .on_conflict_do_nothing(index_elements=[StudioClass.id])
            )
    finally:
        engine.dispose()

    print("Демоданные готовы. Идентификаторы для Swagger:")
    for client_id, name in CLIENTS:
        print(f"X-Client-ID {client_id}  {name}")
    for class_id, title, _ in CLASSES:
        print(f"class_id    {class_id}  {title}")


if __name__ == "__main__":
    main()
