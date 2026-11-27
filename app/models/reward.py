from __future__ import annotations

from datetime import date

from sqlalchemy import Date, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models._mixins import IdMixin


class Reward(IdMixin, Base):
    __tablename__ = "rewards"

    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text)
    image_url: Mapped[str] = mapped_column(String(500))
    image_public_id: Mapped[str | None] = mapped_column(String(255), default=None)
    link: Mapped[str] = mapped_column(String(500))
    date_earned: Mapped[date | None] = mapped_column(Date, default=None)

    def __str__(self) -> str:
        return self.title
