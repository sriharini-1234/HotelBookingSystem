from datetime import date, datetime, time, timedelta
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Channel = Literal["website", "front_desk", "travel_site"]


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("username")
    @classmethod
    def strip_username(cls, value):
        return value.strip()


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=256)
    role: Literal["receptionist"] = "receptionist"

    @field_validator("username")
    @classmethod
    def strip_username(cls, value):
        return value.strip()


class CustomerRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=256)

    @field_validator("username")
    @classmethod
    def strip_username(cls, value):
        return value.strip()

    @field_validator("display_name")
    @classmethod
    def clean_display_name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Full name cannot be blank.")
        return value


def validate_booking_window(
    check_in: date,
    check_out: date,
    check_in_time: time | None,
    check_out_time: time | None,
):
    if check_out < check_in:
        raise ValueError("Check-out must be after check-in.")
    if check_out == check_in:
        if check_in_time is None or check_out_time is None:
            raise ValueError("Day-use bookings need start and end times.")
        if check_in_time.utcoffset() is not None or check_out_time.utcoffset() is not None:
            raise ValueError("Day-use times must use the hotel's local clock without a timezone offset.")
        if check_in_time < time(9) or check_out_time > time(17):
            raise ValueError("Day-use bookings are available between 09:00 and 17:00.")
        if datetime.combine(check_in, check_out_time) - datetime.combine(check_in, check_in_time) < timedelta(hours=1):
            raise ValueError("Day-use bookings must be at least one hour.")
    elif check_in_time is not None or check_out_time is not None:
        raise ValueError("Times are only accepted for same-day bookings.")


class BookingWindow(BaseModel):
    check_in: date
    check_out: date
    check_in_time: time | None = None
    check_out_time: time | None = None

    @model_validator(mode="after")
    def validate_stay(self):
        validate_booking_window(
            self.check_in,
            self.check_out,
            self.check_in_time,
            self.check_out_time,
        )
        return self


class CustomerBookingRequest(BookingWindow):
    model_config = ConfigDict(extra="forbid")
    room_id: int = Field(gt=0)


class BookingRequest(BookingWindow):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    room_id: int = Field(gt=0)
    guest_name: str = Field(min_length=1, max_length=120)
    channel: Channel

    @field_validator("guest_name")
    @classmethod
    def clean_guest_name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Guest name cannot be blank.")
        return value
