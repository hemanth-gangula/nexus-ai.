"""Saved AI Agents chats. A chat is private to the person who started it,
inside one organization; nobody else (admins included) can list or open it."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.agent_chat import AgentConversation, AgentTurn

TITLE_LENGTH = 80


class AgentChatNotFound(Exception):
    pass


def title_for(question: str) -> str:
    text = " ".join(question.split())
    return text if len(text) <= TITLE_LENGTH else text[: TITLE_LENGTH - 1].rstrip() + "…"


class AgentChatService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def list_for_user(self, organization_id: uuid.UUID, user_id: uuid.UUID) -> list[tuple[AgentConversation, int]]:
        turn_count = (
            select(func.count(AgentTurn.id))
            .where(AgentTurn.conversation_id == AgentConversation.id)
            .correlate(AgentConversation)
            .scalar_subquery()
        )
        rows = await self.session.execute(
            select(AgentConversation, turn_count)
            .where(AgentConversation.organization_id == organization_id, AgentConversation.user_id == user_id)
            .order_by(AgentConversation.updated_at.desc(), AgentConversation.created_at.desc())
            .limit(100)
        )
        return [(conv, count) for conv, count in rows.all()]

    async def get(self, organization_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID) -> AgentConversation:
        conv = (
            await self.session.execute(
                select(AgentConversation)
                .where(
                    AgentConversation.id == conversation_id,
                    AgentConversation.organization_id == organization_id,
                    AgentConversation.user_id == user_id,
                )
                .options(selectinload(AgentConversation.turns))
            )
        ).scalar_one_or_none()
        if conv is None:
            raise AgentChatNotFound()
        return conv

    async def create(self, organization_id: uuid.UUID, user_id: uuid.UUID, first_question: str) -> AgentConversation:
        conv = AgentConversation(organization_id=organization_id, user_id=user_id, title=title_for(first_question))
        conv.turns = []
        self.session.add(conv)
        await self.session.flush()
        return conv

    async def add_turn(
        self,
        conv: AgentConversation,
        *,
        question: str,
        dataset_id: uuid.UUID | None,
        dataset_name: str | None,
        response: dict,
        interaction_id: uuid.UUID | None,
    ) -> AgentTurn:
        turn = AgentTurn(
            conversation_id=conv.id,
            position=len(conv.turns),
            question=question,
            dataset_id=dataset_id,
            dataset_name=dataset_name,
            response=response,
            interaction_id=interaction_id,
        )
        conv.turns.append(turn)
        conv.updated_at = datetime.now(UTC)  # onupdate doesn't fire when only a child row changes
        await self.session.commit()
        return turn

    async def delete(self, conv: AgentConversation) -> None:
        await self.session.delete(conv)
        await self.session.commit()
