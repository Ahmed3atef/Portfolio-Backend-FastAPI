from __future__ import annotations

from sqlalchemy import BigInteger, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models._mixins import IdMixin


class SkillCategory(IdMixin, Base):
    __tablename__ = "skill_categories"

    title: Mapped[str] = mapped_column(String(255))

    skills: Mapped[list[Skill]] = relationship(
        back_populates="category",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Skill.id",
    )

    @property
    def items(self) -> list[str]:
        return [skill.name for skill in self.skills]

    def __str__(self) -> str:
        return self.title


class Skill(IdMixin, Base):
    __tablename__ = "skills"

    category_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("skill_categories.id", ondelete="CASCADE"),
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255))

    category: Mapped[SkillCategory] = relationship(back_populates="skills")

    def __str__(self) -> str:
        return self.name
