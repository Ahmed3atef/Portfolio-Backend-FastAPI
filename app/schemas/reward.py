from pydantic import Field

from app.schemas.base import ORMModel


class RewardResponse(ORMModel):
    title: str
    description: str
    image_url: str
    credential_url: str = Field(validation_alias="link")
