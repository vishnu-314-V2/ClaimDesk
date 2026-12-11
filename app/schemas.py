"""Pydantic request and response models for the API."""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class RegisterIn(BaseModel):
    email: str
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=10, max_length=128)
    department: str = Field(min_length=2, max_length=100)


class LoginIn(BaseModel):
    email: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ExpenseIn(BaseModel):
    category: str

    description: str = Field(
        min_length=3,
        max_length=200,
    )

    amount: Decimal = Field(
        gt=0,
        max_digits=12,
        decimal_places=2,
    )

    receipt_hash: str = Field(
        min_length=8,
        max_length=64,
    )


class ClaimCreate(BaseModel):
    expenses: list[ExpenseIn] = Field(min_length=1)


class ClaimOut(BaseModel):
    id: str
    employee_id: int
    department: str
    status: str
    total_amount: Decimal

    model_config = ConfigDict(from_attributes=True)