"""Memory management schema: memory_records and pgvector HNSW index.

Revision ID: 0003_memory_management
Revises: 0002_document_rag
Create Date: 2026-12-11 18:15:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003_memory_management"
down_revision: str | Sequence[str] | None = "0002_document_rag"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSONB_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
_VECTOR_TYPE = Vector(768).with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "memory_records",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("organization_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_conversation_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("memory_type", sa.String(length=24), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("importance", sa.Float(), nullable=False),
        sa.Column("embedding", _VECTOR_TYPE, nullable=False),
        sa.Column("embedding_model", sa.String(length=120), nullable=True),
        sa.Column("access_count", sa.Integer(), nullable=False),
        sa.Column("last_accessed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metadata_json", _JSONB_TYPE, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_memory_records_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_memory_records_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_conversation_id"],
            ["conversations.id"],
            name=op.f("fk_memory_records_source_conversation_id_conversations"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_memory_records")),
    )
    op.create_index(
        op.f("ix_memory_records_organization_id"),
        "memory_records",
        ["organization_id"],
    )
    op.create_index(op.f("ix_memory_records_user_id"), "memory_records", ["user_id"])
    op.create_index(
        op.f("ix_memory_records_source_conversation_id"),
        "memory_records",
        ["source_conversation_id"],
    )
    op.create_index(
        "ix_memory_records_org_user_type",
        "memory_records",
        ["organization_id", "user_id", "memory_type"],
    )
    op.create_index(
        "ix_memory_records_org_user_updated",
        "memory_records",
        ["organization_id", "user_id", "updated_at"],
    )
    op.create_index(
        "ix_memory_records_source_conv",
        "memory_records",
        ["source_conversation_id", "memory_type"],
    )
    if bind.dialect.name == "postgresql":
        op.execute(
            "CREATE INDEX ix_memory_records_embedding_hnsw "
            "ON memory_records USING hnsw (embedding vector_cosine_ops)"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_memory_records_embedding_hnsw")

    op.drop_index("ix_memory_records_source_conv", table_name="memory_records")
    op.drop_index("ix_memory_records_org_user_updated", table_name="memory_records")
    op.drop_index("ix_memory_records_org_user_type", table_name="memory_records")
    op.drop_index(op.f("ix_memory_records_source_conversation_id"), table_name="memory_records")
    op.drop_index(op.f("ix_memory_records_user_id"), table_name="memory_records")
    op.drop_index(op.f("ix_memory_records_organization_id"), table_name="memory_records")
    op.drop_table("memory_records")
