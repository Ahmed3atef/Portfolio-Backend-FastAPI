from __future__ import annotations

from datetime import date

from sqlalchemy import Date, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models._mixins import IdMixin


class Experience(IdMixin, Base):
    __tablename__ = "experiences"

    title: Mapped[str] = mapped_column(String(255))
    company: Mapped[str] = mapped_column(String(255))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date, default=None)
    location: Mapped[str] = mapped_column(String(255))
    tasks: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
    )

    @property
    def dates(self) -> str:
        # Identical to the Django serializer output, e.g. "[January 2023] - [Present]".
        end = self.end_date.strftime("%B %Y") if self.end_date else "Present"
        return f"[{self.start_date.strftime('%B %Y')}] - [{end}]"

    def __str__(self) -> str:
        return self.company
