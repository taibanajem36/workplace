from __future__ import annotations

import re
from datetime import time
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.state import get_state

Weekday = Literal[
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]
AppearanceMode = Literal["light", "dark"]
ColorTheme = Literal["classic", "ocean", "forest", "sunset", "custom"]
CalendarView = Literal["day", "week", "month"]
Language = Literal["en", "ar"]


class ProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    full_name: str = Field(default="", max_length=100)
    job_title: str = Field(default="", max_length=120)
    department: str = Field(default="", max_length=120)
    work_email: str = Field(default="", max_length=254)
    country: str = Field(default="", max_length=100)
    region: str = Field(default="", max_length=100)
    timezone: str = Field(default="", max_length=100)
    annual_leave_entitlement_days: int | None = Field(default=None, ge=0, le=366)
    preferred_language: Language = "en"
    working_days: list[Weekday] = Field(default_factory=list)
    work_start: str = Field(default="", pattern=r"^$|^([01]\d|2[0-3]):[0-5]\d$")
    work_end: str = Field(default="", pattern=r"^$|^([01]\d|2[0-3]):[0-5]\d$")

    @field_validator("work_email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        if value and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Enter a valid work email address.")
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        if value:
            try:
                ZoneInfo(value)
            except (ValueError, ZoneInfoNotFoundError) as error:
                raise ValueError("Enter a valid IANA time zone.") from error
        return value

    @field_validator("working_days")
    @classmethod
    def validate_unique_working_days(cls, value: list[Weekday]) -> list[Weekday]:
        if len(value) != len(set(value)):
            raise ValueError("Each working day may only be selected once.")
        return value

    @model_validator(mode="after")
    def validate_working_hours(self) -> ProfileInput:
        if bool(self.work_start) != bool(self.work_end):
            raise ValueError("Enter both the start and end of working hours.")
        if self.work_start and time.fromisoformat(self.work_start) >= time.fromisoformat(
            self.work_end
        ):
            raise ValueError("The end of the workday must be after its start.")
        return self


class SettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    appearance_mode: AppearanceMode = "light"
    color_theme: ColorTheme = "classic"
    primary_color: str = "#4a5ed8"
    accent_color: str = "#167f78"
    default_calendar_view: CalendarView = "week"
    productivity_preferences: str = Field(default="", max_length=500)

    @field_validator("primary_color", "accent_color")
    @classmethod
    def validate_hex_color(cls, value: str) -> str:
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ValueError("Choose a six-digit hexadecimal color.")
        return value.lower()


def get_profile() -> dict[str, object]:
    state = get_state()
    with state.lock:
        return ProfileInput.model_validate(state.profile).model_dump(mode="json")


def update_profile(payload: object) -> dict[str, object]:
    profile = ProfileInput.model_validate(payload)
    result = profile.model_dump(mode="json")
    state = get_state()
    with state.lock:
        state.profile = result
    return result


def get_settings() -> dict[str, object]:
    state = get_state()
    with state.lock:
        return SettingsInput.model_validate(state.settings).model_dump(mode="json")


def update_settings(payload: object) -> dict[str, object]:
    settings = SettingsInput.model_validate(payload)
    result = settings.model_dump(mode="json")
    state = get_state()
    with state.lock:
        state.settings = result
    return result
