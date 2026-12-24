"""Pydantic schemas for authenticated conversation management APIs."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ConversationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=200)


class ConversationSummaryResponse(BaseModel):
    id: str
    title: str | None = None
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class ConversationListResponse(BaseModel):
    items: list[ConversationSummaryResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class MessageResponse(BaseModel):
    id: str
    sequence_num: int
    role: str
    content: str
    metadata: dict[str, Any] | None = None
    created_at: datetime


class ConversationDetailResponse(BaseModel):
    id: str
    title: str | None = None
    created_at: datetime
    updated_at: datetime
    messages: list[MessageResponse]
    total_messages: int
    page: int
    page_size: int
    total_pages: int
