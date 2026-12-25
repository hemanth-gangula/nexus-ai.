"""AI data retention: removes AI content older than an organization's
retention period.

- AI interactions keep their numbers (kind, outcome, latency, tokens,
  check pass/fail, feedback rating), so usage and quality charts stay
  complete; the question, answer, SQL, errors, check details, grounding
  and feedback comment are cleared, along with the model responses of
  their LLM calls.
- Dataset chats and AI Agents chats are deleted when nothing was said in them for the period.
- Workflow runs requested by the AI agents lose the question they carried.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent_chat import AgentConversation, AgentTurn
from app.models.ai_observability import AIInteraction, AILLMCall
from app.models.chat import ChatConversation, ChatMessage
from app.models.organization import Organization
from app.models.workflow import WorkflowExecution

RETENTION_CHOICES = (7, 30, 90, 180, 365)


def _now() -> datetime:
    return datetime.now(UTC)


async def purge_organization(session: AsyncSession, organization: Organization, now: datetime | None = None) -> dict:
    """Applies the organization's policy. Commits. Returns counts."""
    now = now or _now()
    counts = {"interactions": 0, "llm_calls": 0, "conversations": 0, "agent_conversations": 0, "workflow_runs": 0}
    days = organization.ai_retention_days
    if not days:
        return counts
    cutoff = now - timedelta(days=days)
    org_id = organization.id

    interaction_ids = list(
        (
            await session.execute(
                select(AIInteraction.id).where(
                    AIInteraction.organization_id == org_id,
                    AIInteraction.created_at < cutoff,
                    AIInteraction.content_purged_at.is_(None),
                )
            )
        ).scalars()
    )
    for chunk_start in range(0, len(interaction_ids), 500):
        ids = interaction_ids[chunk_start : chunk_start + 500]
        rows = (await session.execute(select(AIInteraction).where(AIInteraction.id.in_(ids)))).scalars()
        for row in rows:
            row.question = ""
            row.answer_preview = None
            row.generated_sql = None
            row.error_message = None
            row.feedback_comment = None
            row.grounding = None
            # Keep which checks ran and whether they passed, not what they quoted.
            row.checks = [{"name": c.get("name"), "passed": c.get("passed")} for c in (row.checks or [])]
            row.content_purged_at = now
        result = await session.execute(
            update(AILLMCall)
            .where(AILLMCall.interaction_id.in_(ids))
            .values(response_preview=None, error_message=None)
        )
        counts["llm_calls"] += result.rowcount or 0
    counts["interactions"] = len(interaction_ids)

    stale = list(
        (
            await session.execute(
                select(ChatConversation.id).where(
                    ChatConversation.organization_id == org_id, ChatConversation.updated_at < cutoff
                )
            )
        ).scalars()
    )
    if stale:
        # Explicit, so it doesn't depend on the database enforcing ON DELETE CASCADE.
        await session.execute(delete(ChatMessage).where(ChatMessage.conversation_id.in_(stale)))
        await session.execute(delete(ChatConversation).where(ChatConversation.id.in_(stale)))
    counts["conversations"] = len(stale)

    stale_agent = list(
        (
            await session.execute(
                select(AgentConversation.id).where(
                    AgentConversation.organization_id == org_id, AgentConversation.updated_at < cutoff
                )
            )
        ).scalars()
    )
    if stale_agent:
        await session.execute(delete(AgentTurn).where(AgentTurn.conversation_id.in_(stale_agent)))
        await session.execute(delete(AgentConversation).where(AgentConversation.id.in_(stale_agent)))
    counts["agent_conversations"] = len(stale_agent)

    runs = (
        await session.execute(
            select(WorkflowExecution).where(
                WorkflowExecution.organization_id == org_id, WorkflowExecution.created_at < cutoff
            )
        )
    ).scalars()
    for run in runs:
        payload = run.payload or {}
        if "question" in payload:
            run.payload = {k: v for k, v in payload.items() if k != "question"}
            counts["workflow_runs"] += 1

    organization.ai_retention_last_run_at = now
    await session.commit()
    return counts


async def purge_all(session: AsyncSession) -> dict[uuid.UUID, dict]:
    """Runs every organization's policy (the hourly job)."""
    orgs = (
        await session.execute(select(Organization).where(Organization.ai_retention_days.is_not(None)))
    ).scalars().all()
    return {org.id: await purge_organization(session, org) for org in orgs}
