from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class SessionCreate(BaseModel):
    title: str = Field(default="New chat", max_length=200)
    context: dict | None = None


class SessionUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class SessionOut(BaseModel):
    id: UUID
    title: str
    context: dict | None = None
    created_at: datetime
    # Computed recency: newest message timestamp, else the session's own
    # last update (rename). Drives history sorting/grouping in the UI.
    last_activity_at: datetime
    # Conversation persona pin (plan 87a): applies from the next message.
    persona_id: UUID | None = None
    persona_locale: str | None = None

    model_config = {"from_attributes": True}


class ChatAttachmentIn(BaseModel):
    """One reference attachment on a chat message (plan 78).

    v1 kind: `cv` — the CV/cover-letter document enters the prompt as a
    deterministic reference block (never auto-edited by the chat turn).
    """

    kind: Literal["cv"] = "cv"
    cv_id: UUID


class MessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    attachments: list[ChatAttachmentIn] = Field(default_factory=list, max_length=2)


class MessageOut(BaseModel):
    id: UUID
    role: str
    content: str
    metadata_json: dict | None = None
    created_at: datetime
    parent_id: UUID | None = None
    variant_index: int = 1
    variant_count: int = 1
    sibling_ids: list[UUID] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class TreeNodeOut(BaseModel):
    id: UUID
    role: str
    excerpt: str = ""
    parent_id: UUID | None = None
    children: list[UUID] = Field(default_factory=list)
    active_child_id: UUID | None = None


class TreeOut(BaseModel):
    active_root_id: UUID | None = None
    nodes: list[TreeNodeOut] = Field(default_factory=list)


class AssistIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    page: str = Field(default="", max_length=80)
    job_code: str | None = None


class AssistOut(BaseModel):
    answer: str
    referenced_job_codes: list[str] = Field(default_factory=list)
