from pydantic import Field

from app.schemas.base import ORMModel


class ExperienceResponse(ORMModel):
    title: str
    company: str
    dates: str = Field(examples=["[January 2023] - [Present]"])
    location: str
    tasks: list[str]
