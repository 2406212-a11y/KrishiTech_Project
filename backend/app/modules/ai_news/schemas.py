"""AI assistant, RAG knowledge base, and news intelligence schemas (API_SPECIFICATION.md §11, §12)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ConversationCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="New conversation", min_length=1, max_length=120)


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(min_length=1, max_length=4000)


class KnowledgeDocIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=2, max_length=200)
    publisher: str | None = None
    source_url: str | None = None
    published_on: date | None = None
    licence: str | None = None
    language: str = "en"
    crop_ids: list[int] = Field(default_factory=list)
    state_ids: list[int] = Field(default_factory=list)
    content_text: str = Field(min_length=10)


class NewsSourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=120)
    type: Literal["gnews", "rss", "mock"] = "rss"
    url: str = Field(min_length=4, max_length=500)


class NewsIngestItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str
    title: str
    publisher: str
    published_at: datetime | None = None
    snippet: str


class NewsIngestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: int | None = None
    articles: list[NewsIngestItemIn] = Field(default_factory=list)


class NewsInsightPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    price_direction: Literal["up", "down", "neutral", "unclear"] | None = None
    event_type: str | None = None
    is_hidden: bool | None = None
    note: str | None = None


class AssistantReplyOut(BaseModel):
    user_message_id: uuid.UUID
    assistant_message_id: uuid.UUID
    content: str
    citations: list[dict[str, Any]]
    pending_action: dict[str, Any] | None = None
    is_simulated: bool
