"""Persistent episodic and semantic memory ORM model with pgvector indexing."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONBType, TimestampMixin
from app.db.models.document import EmbeddingVectorType

if TYPE_CHECKING:
    from app.db.models.conversation import Conversation
    from app.db.models.organization import Organization
    from app.db.models.user import User


class MemoryRecord(Base, TimestampMixin):
    """Long-term episodic or semantic memory entry scoped by tenant and user."""

    __tablename__ = "memory_records"
    __table_args__ = (
        Index("ix_memory_records_org_user_type", "organization_id", "user_id", "memory_type"),
        Index("ix_memory_records_org_user_updated", "organization_id", "user_id", "updated_at"),
        Index("ix_memory_records_source_conv", "source_conversation_id", "memory_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    source_conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    memory_type: Mapped[str] = mapped_column(String(24), nullable=False)
    category: Mapped[str] = mapped_column(String(48), default="fact", nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    importance: Mapped[float] = mapped_column(Float, default=0.7, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(EmbeddingVectorType, nullable=False)
    embedding_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    access_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_accessed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONBType,
        default=dict,
        nullable=False,
    )

    organization: Mapped["Organization"] = relationship(back_populates="memories")
    user: Mapped["User"] = relationship(back_populates="memories")
    source_conversation: Mapped["Conversation | None"] = relationship()
