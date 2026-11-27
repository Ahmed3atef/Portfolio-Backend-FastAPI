from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class ContactRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=255)
    email: EmailStr = Field(max_length=254)
    message: str = Field(min_length=1, max_length=5000)
    # Honeypot: real visitors never see or fill this field; bots often do.
    website: str = Field(default="", max_length=200)

    @field_validator("name")
    @classmethod
    def _no_header_injection(cls, value: str) -> str:
        if "\r" in value or "\n" in value:
            msg = "Name must be a single line"
            raise ValueError(msg)
        return value


class ContactResponse(BaseModel):
    message: str = "ok"
