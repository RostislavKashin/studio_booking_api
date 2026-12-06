from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.models import BookingStatus


class ClassView(BaseModel):
    id: UUID
    title: str
    starts_at: AwareDatetime
    capacity: int
    available_spots: int = Field(description="Число мест без подтверждённой брони")


class BookingView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    class_id: UUID
    client_id: UUID
    status: BookingStatus
    created_at: AwareDatetime


class ErrorView(BaseModel):
    detail: str
