"""Declarative description of each model in the admin panel.

One generic set of routes and templates renders every resource from these
specs, which keeps behaviour (and security checks) identical everywhere.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from sqlalchemy.orm import selectinload
from sqlalchemy.orm.interfaces import LoaderOption

from app.admin import forms
from app.models import Experience, Profile, Project, Reward, SkillCategory, User
from app.services.security import MIN_PASSWORD_LENGTH
from app.services.storage import Folder, ResourceType


class Kind(StrEnum):
    TEXT = "text"
    TEXTAREA = "textarea"
    URL = "url"
    EMAIL = "email"
    PHONE = "tel"
    DATE = "date"
    LINES = "lines"  # textarea, one item per line → list[str]
    BOOL = "bool"
    PASSWORD = "password"
    USER = "user"  # <select> of users
    IMAGE = "image"
    PDF = "pdf"


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    kind: Kind = Kind.TEXT
    required: bool = True
    help: str = ""
    max_length: int | None = None


@dataclass(frozen=True)
class FileField:
    """Where an uploaded file goes and which model columns store it."""

    folder: Folder
    resource_type: ResourceType
    url_attr: str
    public_id_attr: str
    extension: str = ""


@dataclass(frozen=True)
class Column:
    label: str
    getter: Callable[[Any], Any]
    is_image: bool = False


@dataclass(frozen=True)
class Resource:
    slug: str
    title: str
    singular: str
    model: type
    form: type[forms.AdminForm]
    fields: tuple[Field, ...]
    columns: tuple[Column, ...]
    order_by: tuple[Any, ...]
    files: dict[str, FileField] = field(default_factory=dict)
    load_options: tuple[LoaderOption, ...] = ()
    # Form fields that aren't plain column assignments (handled in the router).
    special_fields: frozenset[str] = frozenset()

    def file_field(self, name: str) -> FileField:
        return self.files[name]


def _attr(name: str) -> Callable[[Any], Any]:
    return lambda obj: getattr(obj, name)


_PROFILE_IMAGE = FileField(
    Folder.PROFILE_IMAGES,
    ResourceType.IMAGE,
    "image_url",
    "image_public_id",
)
_CV = FileField(Folder.CV_FILES, ResourceType.RAW, "cv_url", "cv_public_id", ".pdf")


RESOURCES: dict[str, Resource] = {
    r.slug: r
    for r in (
        Resource(
            slug="profiles",
            title="Profiles",
            singular="Profile",
            model=Profile,
            form=forms.ProfileForm,
            fields=(
                Field("user_id", "User", Kind.USER),
                Field("title", "Title", max_length=255),
                Field("image", "Profile image", Kind.IMAGE),
                Field("description", "Description", Kind.TEXTAREA, required=False),
                Field("phone", "Phone", Kind.PHONE, max_length=20),
                Field("location", "Location", max_length=255),
                Field("facebook_url", "Facebook URL", Kind.URL),
                Field("github_url", "GitHub URL", Kind.URL),
                Field("instagram_url", "Instagram URL", Kind.URL),
                Field("linkedin_url", "LinkedIn URL", Kind.URL),
                Field("cv", "CV (PDF)", Kind.PDF),
                Field("game_url", "Game URL", Kind.URL),
            ),
            columns=(
                Column("Image", _attr("image_url"), is_image=True),
                Column("First name", lambda p: p.user.first_name),
                Column("Last name", lambda p: p.user.last_name),
                Column("Title", _attr("title")),
            ),
            order_by=(Profile.id,),
            files={"image": _PROFILE_IMAGE, "cv": _CV},
            load_options=(selectinload(Profile.user),),
        ),
        Resource(
            slug="skill-categories",
            title="Skill categories",
            singular="Skill category",
            model=SkillCategory,
            form=forms.SkillCategoryForm,
            fields=(
                Field("title", "Title", max_length=255),
                Field(
                    "skills",
                    "Skills",
                    Kind.LINES,
                    required=False,
                    help="One skill per line.",
                ),
            ),
            columns=(
                Column("Title", _attr("title")),
                Column("Skills", lambda c: ", ".join(c.items)),
            ),
            order_by=(SkillCategory.id,),
            load_options=(selectinload(SkillCategory.skills),),
            special_fields=frozenset({"skills"}),
        ),
        Resource(
            slug="experiences",
            title="Experience",
            singular="Experience",
            model=Experience,
            form=forms.ExperienceForm,
            fields=(
                Field("title", "Title", max_length=255),
                Field("company", "Company", max_length=255),
                Field("start_date", "Start date", Kind.DATE),
                Field("end_date", "End date", Kind.DATE, required=False, help="Leave empty for “Present”."),
                Field("location", "Location", max_length=255),
                Field("tasks", "Tasks", Kind.LINES, required=False, help="One task per line."),
            ),
            columns=(
                Column("Title", _attr("title")),
                Column("Company", _attr("company")),
                Column("Dates", _attr("dates")),
            ),
            order_by=(Experience.start_date.desc(), Experience.end_date.desc().nulls_first()),
        ),
        Resource(
            slug="projects",
            title="Projects",
            singular="Project",
            model=Project,
            form=forms.ProjectForm,
            fields=(
                Field("title", "Title", max_length=255),
                Field("description", "Description", Kind.TEXTAREA),
                Field("image", "Image", Kind.IMAGE),
                Field("source_link", "Source link", Kind.URL),
                Field("demo_link", "Demo link", Kind.URL, required=False),
            ),
            columns=(
                Column("Image", _attr("image_url"), is_image=True),
                Column("Title", _attr("title")),
                Column("Source", _attr("source_link")),
            ),
            order_by=(Project.id,),
            files={
                "image": FileField(
                    Folder.PROJECT_IMAGES,
                    ResourceType.IMAGE,
                    "image_url",
                    "image_public_id",
                ),
            },
        ),
        Resource(
            slug="rewards",
            title="Rewards",
            singular="Reward",
            model=Reward,
            form=forms.RewardForm,
            fields=(
                Field("title", "Title", max_length=255),
                Field("description", "Description", Kind.TEXTAREA),
                Field("image", "Image", Kind.IMAGE),
                Field("link", "Credential link", Kind.URL),
                Field("date_earned", "Date earned", Kind.DATE, required=False),
            ),
            columns=(
                Column("Image", _attr("image_url"), is_image=True),
                Column("Title", _attr("title")),
                Column("Date earned", _attr("date_earned")),
            ),
            order_by=(Reward.date_earned.desc().nulls_first(), Reward.id),
            files={
                "image": FileField(
                    Folder.REWARD_IMAGES,
                    ResourceType.IMAGE,
                    "image_url",
                    "image_public_id",
                ),
            },
        ),
        Resource(
            slug="users",
            title="Users",
            singular="User",
            model=User,
            form=forms.UserForm,
            fields=(
                Field("email", "Email", Kind.EMAIL, max_length=254),
                Field("first_name", "First name", required=False, max_length=150),
                Field("last_name", "Last name", required=False, max_length=150),
                Field("is_active", "Active", Kind.BOOL, required=False),
                Field("is_admin", "Admin (can log in here)", Kind.BOOL, required=False),
                Field(
                    "password",
                    "Password",
                    Kind.PASSWORD,
                    required=False,
                    help=(
                        f"At least {MIN_PASSWORD_LENGTH} characters. "
                        "Leave empty to keep the current password."
                    ),
                ),
            ),
            columns=(
                Column("Email", _attr("email")),
                Column("Name", _attr("full_name")),
                Column("Admin", _attr("is_admin")),
                Column("Active", _attr("is_active")),
            ),
            order_by=(User.id,),
            special_fields=frozenset({"password"}),
        ),
    )
}
