"""Pydantic models that validate admin form submissions."""

from datetime import date
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    HttpUrl,
    StringConstraints,
    TypeAdapter,
    model_validator,
)

from app.services.security import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH

_http_url = TypeAdapter(HttpUrl)


def _empty_to_none(value: object) -> object:
    if isinstance(value, str) and not value.strip():
        return None
    return value


def _check_url(value: str) -> str:
    # Validate as an http(s) URL but store exactly what the admin typed
    # (HttpUrl would normalise it, e.g. by appending a trailing slash).
    _http_url.validate_python(value)
    return value


def _lines(value: object) -> object:
    if isinstance(value, str):
        return [line.strip() for line in value.splitlines() if line.strip()]
    return value


ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]
NameText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=150)]
Url = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
    AfterValidator(_check_url),
]
OptionalUrl = Annotated[Url | None, BeforeValidator(_empty_to_none)]
OptionalDate = Annotated[date | None, BeforeValidator(_empty_to_none)]
OptionalLongText = Annotated[LongText | None, BeforeValidator(_empty_to_none)]
Lines = Annotated[list[ShortText], BeforeValidator(_lines)]
LongLines = Annotated[
    list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]],
    BeforeValidator(_lines),
]


class AdminForm(BaseModel):
    model_config = ConfigDict(extra="ignore")


class ProfileForm(AdminForm):
    user_id: int
    title: ShortText
    description: OptionalLongText = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
    location: ShortText
    facebook_url: Url
    github_url: Url
    instagram_url: Url
    linkedin_url: Url
    game_url: Url


class SkillCategoryForm(AdminForm):
    title: ShortText
    skills: Lines = []


class ExperienceForm(AdminForm):
    title: ShortText
    company: ShortText
    start_date: date
    end_date: OptionalDate = None
    location: ShortText
    tasks: LongLines = []

    @model_validator(mode="after")
    def _dates_in_order(self) -> Self:
        if self.end_date and self.end_date < self.start_date:
            msg = "End date cannot be before the start date"
            raise ValueError(msg)
        return self


class ProjectForm(AdminForm):
    title: ShortText
    description: LongText
    source_link: Url
    demo_link: OptionalUrl = None


class RewardForm(AdminForm):
    title: ShortText
    description: LongText
    link: Url
    date_earned: OptionalDate = None


class UserForm(AdminForm):
    email: Annotated[EmailStr, StringConstraints(max_length=254)]
    first_name: NameText = ""
    last_name: NameText = ""
    is_active: bool = False
    is_admin: bool = False
    password: Annotated[
        Annotated[str, StringConstraints(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)]
        | None,
        BeforeValidator(_empty_to_none),
    ] = None
