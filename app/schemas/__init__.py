"""Pydantic API schemas, one module per domain.

Response field names and order match the old DRF serializers exactly.
"""

from app.schemas.base import DetailResponse, ORMModel
from app.schemas.contact import ContactRequest, ContactResponse
from app.schemas.experience import ExperienceResponse
from app.schemas.profile import ProfileResponse
from app.schemas.project import ProjectResponse
from app.schemas.reward import RewardResponse
from app.schemas.skill import SkillCategoryResponse

__all__ = [
    "ContactRequest",
    "ContactResponse",
    "DetailResponse",
    "ExperienceResponse",
    "ORMModel",
    "ProfileResponse",
    "ProjectResponse",
    "RewardResponse",
    "SkillCategoryResponse",
]
