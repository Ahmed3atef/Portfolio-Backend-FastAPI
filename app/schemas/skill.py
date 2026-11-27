from app.schemas.base import ORMModel


class SkillCategoryResponse(ORMModel):
    title: str
    items: list[str]  # skill names only, as the DRF serializer returned
