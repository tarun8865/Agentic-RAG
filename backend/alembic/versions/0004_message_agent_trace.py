"""Add nullable trace_json column to messages for persisted LangGraph traces.

Revision ID: 0004_message_agent_trace
Revises: 0003_memory_management
Create Date: 2026-12-11 18:25:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004_message_agent_trace"
down_revision: str | Sequence[str] | None = "0003_memory_management"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSONB_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column("messages", sa.Column("trace_json", _JSONB_TYPE, nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "trace_json")
