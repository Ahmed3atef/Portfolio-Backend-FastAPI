from pydantic import Field

from app.schemas.base import ORMModel


class ProjectResponse(ORMModel):
    title: str
    description: str
    image_url: str
    source_url: str = Field(validation_alias="source_link")
    demo_url: str | None = Field(validation_alias="demo_link")
