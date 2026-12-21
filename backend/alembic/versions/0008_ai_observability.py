"""add AI observability and evaluation tables (Module 13)

Revision ID: 0008_ai_observability
Revises: 0007_org_management_audit
Create Date: 2026-12-21

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0008_ai_observability"
down_revision: Union[str, None] = "0007_org_management_audit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _id() -> list:
    return [sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True)]


def _timestamps() -> list:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    ]


def _org() -> sa.Column:
    return sa.Column(
        "organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "ai_interactions",
        *_id(),
        _org(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id")),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("datasets.id")),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("outcome", sa.String(30), nullable=False),
        sa.Column("answer_preview", sa.Text),
        sa.Column("generated_sql", sa.Text),
        sa.Column("error_message", sa.Text),
        sa.Column("total_latency_ms", sa.Integer, nullable=False, server_default="0"),
        sa.Column("llm_call_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("prompt_tokens", sa.Integer),
        sa.Column("completion_tokens", sa.Integer),
        sa.Column("total_tokens", sa.Integer),
        sa.Column("checks", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("checks_passed", sa.Boolean),
        sa.Column("grounding", postgresql.JSONB),
        sa.Column("groundedness_score", sa.Float),
        sa.Column("feedback_rating", sa.SmallInteger),
        sa.Column("feedback_comment", sa.Text),
        sa.Column("feedback_at", sa.DateTime(timezone=True)),
        *_timestamps(),
    )
    op.create_index("ix_ai_interactions_organization_id", "ai_interactions", ["organization_id"])
    op.create_index("ix_ai_interactions_outcome", "ai_interactions", ["outcome"])
    op.create_index("ix_ai_interactions_org_created_at", "ai_interactions", ["organization_id", "created_at"])

    op.create_table(
        "ai_eval_runs",
        *_id(),
        _org(),
        sa.Column("triggered_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id")),
        sa.Column("suite", sa.String(50), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("case_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("passed_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("metrics", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("error_message", sa.Text),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        *_timestamps(),
    )
    op.create_index("ix_ai_eval_runs_organization_id", "ai_eval_runs", ["organization_id"])

    op.create_table(
        "ai_eval_results",
        *_id(),
        sa.Column(
            "run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("ai_eval_runs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("case_id", sa.String(100), nullable=False),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("passed", sa.Boolean, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("generated_sql", sa.Text),
        sa.Column("actual_rows_preview", postgresql.JSONB),
        sa.Column("expected", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("groundedness_score", sa.Float),
        sa.Column("latency_ms", sa.Integer, nullable=False, server_default="0"),
        sa.Column("total_tokens", sa.Integer),
        *_timestamps(),
    )
    op.create_index("ix_ai_eval_results_run_id", "ai_eval_results", ["run_id"])

    op.create_table(
        "ai_llm_calls",
        *_id(),
        _org(),
        sa.Column(
            "interaction_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("ai_interactions.id", ondelete="CASCADE"),
        ),
        sa.Column("eval_run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("ai_eval_runs.id", ondelete="CASCADE")),
        sa.Column("purpose", sa.String(50), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("fallback_from", sa.String(100)),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("latency_ms", sa.Integer, nullable=False),
        sa.Column("prompt_tokens", sa.Integer),
        sa.Column("completion_tokens", sa.Integer),
        sa.Column("total_tokens", sa.Integer),
        sa.Column("error_message", sa.Text),
        sa.Column("response_preview", sa.Text),
        *_timestamps(),
    )
    op.create_index("ix_ai_llm_calls_organization_id", "ai_llm_calls", ["organization_id"])
    op.create_index("ix_ai_llm_calls_interaction_id", "ai_llm_calls", ["interaction_id"])
    op.create_index("ix_ai_llm_calls_eval_run_id", "ai_llm_calls", ["eval_run_id"])
    op.create_index("ix_ai_llm_calls_org_created_at", "ai_llm_calls", ["organization_id", "created_at"])


def downgrade() -> None:
    op.drop_table("ai_llm_calls")
    op.drop_table("ai_eval_results")
    op.drop_table("ai_eval_runs")
    op.drop_table("ai_interactions")
