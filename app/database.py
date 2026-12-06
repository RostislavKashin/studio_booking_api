import os
from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session


def make_engine() -> Engine:
    return create_engine(
        os.environ["DATABASE_URL"],
        isolation_level="READ COMMITTED",
        pool_pre_ping=True,
    )


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        yield session
