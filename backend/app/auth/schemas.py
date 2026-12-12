"""Schemas Pydantic do módulo auth."""

from __future__ import annotations

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str
    password: str


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
    expires_in: int = Field(description="Tempo de vida do access token em segundos")


class RefreshOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class GroupOut(BaseModel):
    id: int
    name: str


class UserOut(BaseModel):
    id: int
    username: str
    first_name: str
    last_name: str
    email: str
    is_superuser: bool
    is_staff: bool
    groups: list[GroupOut]
    scopes: list[str]


class MeOut(UserOut):
    pass


TokenOut.model_rebuild()
UserOut.model_rebuild()
MeOut.model_rebuild()
