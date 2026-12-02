from datetime import date, datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from .scheduling import IST

Role = Literal["employee", "manager", "intern"]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    role: Role


class RoomIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    capacity: int = Field(gt=0, le=100)


class RoomOut(RoomIn):
    model_config = ConfigDict(from_attributes=True)

    id: int


class BookingIn(BaseModel):
    room_id: int
    creator_id: int
    title: str = Field(default="", max_length=200)
    attendee_ids: list[int] = Field(default_factory=list)
    start: datetime
    end: datetime

    @field_validator("start", "end")
    @classmethod
    def normalise_datetime(cls, value: datetime) -> datetime:
        """Convert to naive office time (IST), which is how bookings are stored.

        Times without an offset are taken to be IST already.
        """
        if value.tzinfo is not None:
            value = value.astimezone(IST).replace(tzinfo=None)
        return value.replace(second=0, microsecond=0)

    @model_validator(mode="after")
    def check_order(self) -> "BookingIn":
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class BookingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    room: RoomOut
    creator_id: int
    attendees: list[UserOut]
    start: datetime
    end: datetime

    @field_serializer("start", "end")
    def with_office_offset(self, value: datetime) -> datetime:
        return value.replace(tzinfo=IST)


class SuggestIn(BaseModel):
    requester_id: int
    attendee_ids: list[int] = Field(default_factory=list)
    duration_minutes: int = Field(ge=15, le=240, multiple_of=15)
    date: date


class Slot(BaseModel):
    start: datetime
    end: datetime


class SuggestOut(BaseModel):
    slots: list[Slot]
