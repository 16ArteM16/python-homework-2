"""API schemas for the two task types."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginInput(BaseModel):
    """Login credentials."""

    username: str
    password: str


class TokenOutput(BaseModel):
    """Issued bearer token."""

    access_token: str
    token_type: str = "bearer"
    expires_at: datetime


class BusyInput(BaseModel):
    """Duration of CPU work."""

    model_config = ConfigDict(extra="forbid")

    seconds: int = Field(ge=1, le=60)


class BusyResult(BaseModel):
    """CPU work result."""

    iterations: int
    checksum: float
    elapsed_seconds: float


class PiInput(BaseModel):
    """Monte Carlo computation limit."""

    model_config = ConfigDict(extra="forbid")

    seconds: int = Field(ge=5, le=60)
    batch_size: int = Field(default=100_000, ge=10_000, le=1_000_000)


class PiResult(BaseModel):
    """Monte Carlo output."""

    pi: float
    points: int
    absolute_error: float
    elapsed_seconds: float


class RunInput(BaseModel):
    """Submission with task-specific parameters."""

    task_type: Literal["busy", "pi"]
    parameters: dict


class RunOutput(BaseModel):
    """Public run state."""

    model_config = ConfigDict(from_attributes=True)
    id: int
    status: str
    error: str | None
    created_at: datetime
    parameters: dict


class TaskOutput(BaseModel):
    """Task metadata with schema names."""

    name: str
    description: str
    input_schema: dict
    result_schema: dict
