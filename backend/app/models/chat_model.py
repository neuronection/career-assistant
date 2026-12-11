import uuid

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, StructuredJSON, TimestampMixin, UUIDPrimaryKeyMixin


class ChatSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A chatbot conversation, optionally anchored to a page context."""

    __tablename__ = "chat_sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="New chat")
    context: Mapped[dict | None] = mapped_column(StructuredJSON, nullable=True)
    # Branch-tree pointer: which root-level
    # message the visible conversation starts from. Service-enforced.
    active_root_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    # Conversation persona pin (plan 87a): the persona applies from the next
    # message; SET NULL keeps old conversations when a persona is removed.
    persona_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ai_personas.id", ondelete="SET NULL"), nullable=True, index=True
    )
    persona_locale: Mapped[str | None] = mapped_column(String(20), nullable=True)

    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ChatMessage.created_at",
    )


class ChatMessage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One message inside a chat session."""

    __tablename__ = "chat_messages"

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict | None] = mapped_column(StructuredJSON, nullable=True)
    # Branch-tree linkage: parent + which
    # child continues the visible path. Plain UUIDs, service-enforced.
    parent_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)
    active_child_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True, index=True)

    session: Mapped[ChatSession] = relationship(back_populates="messages")
