from __future__ import annotations

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models._mixins import IdMixin


class Project(IdMixin, Base):
    __tablename__ = "projects"

    title: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text)
    image_url: Mapped[str] = mapped_column(String(500))
    image_public_id: Mapped[str | None] = mapped_column(String(255), default=None)
    source_link: Mapped[str] = mapped_column(String(500))
    demo_link: Mapped[str | None] = mapped_column(String(500), default=None)

    def __str__(self) -> str:
        return self.title
