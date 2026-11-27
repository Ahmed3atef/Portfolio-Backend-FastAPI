from __future__ import annotations

from sqlalchemy import BigInteger, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models._mixins import IdMixin
from app.models.user import User


class Profile(IdMixin, Base):
    __tablename__ = "profiles"

    user_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
    )
    title: Mapped[str] = mapped_column(String(255))
    image_url: Mapped[str] = mapped_column(String(500))
    image_public_id: Mapped[str | None] = mapped_column(String(255), default=None)
    description: Mapped[str | None] = mapped_column(Text, default=None)
    phone: Mapped[str] = mapped_column(String(20))
    location: Mapped[str] = mapped_column(String(255))
    facebook_url: Mapped[str] = mapped_column(String(500))
    github_url: Mapped[str] = mapped_column(String(500))
    instagram_url: Mapped[str] = mapped_column(String(500))
    linkedin_url: Mapped[str] = mapped_column(String(500))
    cv_url: Mapped[str] = mapped_column(String(500))
    cv_public_id: Mapped[str | None] = mapped_column(String(255), default=None)
    game_url: Mapped[str] = mapped_column(String(500))

    user: Mapped[User] = relationship()

    # Read by the API schema (Django exposed these from the related user).
    @property
    def name(self) -> str:
        return self.user.full_name

    @property
    def email(self) -> str:
        return self.user.email

    def __str__(self) -> str:
        # Don't touch self.user here: lazy-loading isn't allowed with async sessions.
        return self.title
