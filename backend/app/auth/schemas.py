"""Request and response shapes for auth."""

from typing import Final

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.users.models import Role

MIN_PASSWORD_LENGTH: Final = 12
MAX_PASSWORD_LENGTH: Final = 128


class SignupRequest(BaseModel):
    """Only email and password: any other field, such as `role`, is ignored. New accounts are viewers."""

    email: EmailStr
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: Role
