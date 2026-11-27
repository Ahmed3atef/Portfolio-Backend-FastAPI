from pydantic import BaseModel, ConfigDict


class ORMModel(BaseModel):
    """Base for response models built from SQLAlchemy objects."""

    model_config = ConfigDict(from_attributes=True)


class DetailResponse(BaseModel):
    """Error body, e.g. ``{"detail": "No profiles found."}``."""

    detail: str
