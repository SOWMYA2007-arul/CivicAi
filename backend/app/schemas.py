"""Pydantic request/response schemas (input validation)."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    phone: str | None = Field(default=None, pattern=r"^[0-9+\- ]{7,20}$")
    preferred_language: str = Field(default="en", pattern=r"^(en|ta|tanglish)$")

    @field_validator("password")
    @classmethod
    def strong_enough(cls, v: str) -> str:
        if v.isalpha() or v.isdigit():
            raise ValueError("Password must contain letters and numbers")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: int
    full_name: str
    email: str
    phone: str | None
    role: str
    preferred_language: str
    department: str | None = None
    officer_level: int | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ProfileIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, pattern=r"^[0-9+\- ]{7,20}$")
    preferred_language: str | None = Field(default=None, pattern=r"^(en|ta|tanglish)$")


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class GpsIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    accuracy: float | None = Field(default=None, ge=0, le=100000)


class QuestionIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)


class FeedbackIn(BaseModel):
    is_resolved: bool
    rating: int | None = Field(default=None, ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)


class OfficerUpdateIn(BaseModel):
    update_type: str = Field(pattern=r"^(progress|delay|expected_date|note)$")
    message: str = Field(min_length=3, max_length=2000)
    expected_completion_date: datetime | None = None


class ResolveIn(BaseModel):
    message: str = Field(min_length=3, max_length=2000)


class DepartmentIn(BaseModel):
    code: str = Field(min_length=2, max_length=20, pattern=r"^[A-Z0-9_]+$")
    name: str = Field(min_length=3, max_length=120)
    description: str | None = None


class DepartmentPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    is_active: bool | None = None


class OfficerIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    department_id: int
    designation: str = "Assistant Engineer"
    level: int = Field(default=1, ge=1, le=2)


class CategoryPatch(BaseModel):
    department_id: int | None = None
    name: str | None = None
    is_active: bool | None = None


class ReviewIn(BaseModel):
    action: str = Field(pattern=r"^(accept|correct)$")
    category: str | None = None
    priority: str | None = Field(default=None, pattern=r"^(normal|high|emergency)$")
    note: str | None = None


class ReassignIn(BaseModel):
    department_id: int
    reason: str = Field(min_length=3, max_length=255)
