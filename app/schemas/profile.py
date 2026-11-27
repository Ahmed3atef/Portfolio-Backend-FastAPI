from app.schemas.base import ORMModel


class ProfileResponse(ORMModel):
    # Field order matches the old DRF ProfileSerializer.
    name: str
    title: str
    image_url: str
    description: str | None
    phone: str
    email: str
    location: str
    facebook_url: str
    github_url: str
    instagram_url: str
    linkedin_url: str
    cv_url: str
    game_url: str
