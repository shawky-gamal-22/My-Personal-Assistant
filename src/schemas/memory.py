from typing import Literal
from pydantic import BaseModel, Field


class MemoryOperation(BaseModel):
    action: Literal["ADD", "UPDATE", "DELETE"] = Field(
        description="ADD for a new durable fact, UPDATE to modify an existing memory_id, DELETE if invalidated."
    )
    memory_id: str | None = Field(
        default=None,
        description="Required ONLY when action is UPDATE or DELETE (must match an existing ID from the provided list).",
    )
    category: Literal["profile", "preference", "project", "constraint"] = Field(
        description="Category of the user fact."
    )
    content: str = Field(
        description="Concise, standalone third-person statement about the user."
    )
    importance: int = Field(
        ge=1,
        le=5,
        description="1 (minor) to 5 (critical permanent constraint/identity).",
    )


class MemoryExtractionResult(BaseModel):
    operations: list[MemoryOperation] = Field(
        default_factory=list,
        description="List of memory operations. MUST be empty [] if the message contains no new personal facts.",
    )


class MemoryUpsertRequest(BaseModel):
    category: Literal["profile", "preference", "project", "constraint"]
    content: str = Field(min_length=1, max_length=500)
    importance: int = Field(default=3, ge=1, le=5)
