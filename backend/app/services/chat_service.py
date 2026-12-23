"""Dataset chat. Each message is planned by the LLM as one of:

- a question: answered through the same read-only NL-to-SQL path as /ai/ask
  (validated SELECT, executed on a copy, explained, checked);
- a change: turned into ETL steps from a fixed list, previewed on a copy, and
  stored as a proposal. Nothing changes until someone with analyst access
  applies it, and applying writes a NEW dataset (the original is kept);
- a reply: greetings, help, or something the table can't answer.
"""

import logging
import math
import time
import uuid
from datetime import date, datetime

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.ai.chat_prompts import (
    ALLOWED_CHANGE_STEPS,
    build_chat_planner_prompt,
    build_chat_planner_user_prompt,
    parse_planner_output,
)
from app.ai.groq_client import AIQuotaExceededError, ChatClient
from app.etl.transformations import InvalidTransformationError, apply_steps
from app.models.chat import ChatConversation, ChatMessage
from app.models.dataset import Dataset
from app.models.user import User
from app.observability.checks import evaluate_nl_sql
from app.observability.recording import traced
from app.observability.tracing import llm_purpose
from app.services.ai_observability_service import AIObservabilityService
from app.services.ai_service import AiService
from app.services.etl_service import EtlService

logger = logging.getLogger("nexus.chat")

MAX_STORED_ROWS = 200
PREVIEW_ROWS = 8


class ChatNotFound(Exception):
    pass


class ChatActionError(Exception):
    pass


def load_frame(dataset: Dataset) -> pd.DataFrame:
    return pd.read_csv(dataset.storage_path) if dataset.source_type.value == "csv" else pd.read_excel(dataset.storage_path)


def json_safe(value):
    """Makes query results storable as JSON (no NaN, numpy scalars or timestamps)."""
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            value = value.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, (datetime, date, pd.Timestamp)):
        return value.isoformat()
    if value is pd.NaT:
        return None
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _history_text(message: ChatMessage) -> str:
    if message.kind == "answer" and message.data.get("sql"):
        return f"{message.content} (SQL used: {message.data['sql']})"
    if message.kind == "change":
        return f"Proposed change: {message.content} [{message.status}]"
    return message.content


class DatasetChatService:
    def __init__(self, session: AsyncSession, chat_client: ChatClient | None):
        self.session = session
        self.chat_client = chat_client

    # ---------- conversations ----------

    async def list_conversations(self, org_id: uuid.UUID, dataset_id: uuid.UUID, user: User) -> list[ChatConversation]:
        result = await self.session.execute(
            select(ChatConversation)
            .where(
                ChatConversation.organization_id == org_id,
                ChatConversation.dataset_id == dataset_id,
                ChatConversation.user_id == user.id,
            )
            .order_by(ChatConversation.updated_at.desc())
            .limit(50)
        )
        return list(result.scalars())

    async def get_conversation(self, org_id: uuid.UUID, conversation_id: uuid.UUID, user: User) -> ChatConversation:
        conversation = (
            await self.session.execute(
                select(ChatConversation).where(
                    ChatConversation.id == conversation_id,
                    ChatConversation.organization_id == org_id,
                    ChatConversation.user_id == user.id,
                )
            )
        ).scalar_one_or_none()
        if conversation is None:
            raise ChatNotFound("Conversation not found")
        return conversation

    async def messages(self, conversation: ChatConversation) -> list[ChatMessage]:
        result = await self.session.execute(
            select(ChatMessage).where(ChatMessage.conversation_id == conversation.id).order_by(ChatMessage.position)
        )
        return list(result.scalars())

    async def delete_conversation(self, conversation: ChatConversation) -> None:
        await self.session.delete(conversation)
        await self.session.commit()

    # ---------- sending ----------

    async def send(
        self, org_id: uuid.UUID, dataset: Dataset, user: User, text: str, conversation_id: uuid.UUID | None
    ) -> tuple[ChatConversation, list[ChatMessage]]:
        if conversation_id is None:
            conversation = ChatConversation(
                organization_id=org_id, dataset_id=dataset.id, user_id=user.id, title=text.strip()[:80] or "New chat"
            )
            self.session.add(conversation)
            await self.session.flush()
            earlier: list[ChatMessage] = []
        else:
            conversation = await self.get_conversation(org_id, conversation_id, user)
            if conversation.dataset_id != dataset.id:
                raise ChatNotFound("Conversation not found")
            earlier = await self.messages(conversation)

        position = (
            await self.session.execute(
                select(func.coalesce(func.max(ChatMessage.position), -1)).where(
                    ChatMessage.conversation_id == conversation.id
                )
            )
        ).scalar_one() + 1
        user_message = ChatMessage(
            conversation_id=conversation.id, position=position, role="user", kind="text", content=text.strip(), data={}
        )
        self.session.add(user_message)

        reply = await self._respond(org_id, dataset, user, text.strip(), earlier)
        reply.conversation_id = conversation.id
        reply.position = position + 1
        self.session.add(reply)
        conversation.updated_at = datetime.now().astimezone()
        await self.session.commit()
        return conversation, [user_message, reply]

    async def _respond(
        self, org_id: uuid.UUID, dataset: Dataset, user: User, text: str, earlier: list[ChatMessage]
    ) -> ChatMessage:
        def assistant(kind: str, content: str, data: dict | None = None, **extra) -> ChatMessage:
            return ChatMessage(role="assistant", kind=kind, content=content, data=json_safe(data or {}), **extra)

        if self.chat_client is None:
            return assistant(
                "error", "The AI model isn't configured on this server (GROQ_API_KEY is missing), so I can't answer yet."
            )

        df = await run_in_threadpool(load_frame, dataset)
        columns = [{"name": c.name, "inferred_type": c.inferred_type} for c in dataset.columns]
        history = [{"role": m.role, "text": _history_text(m)} for m in earlier]
        client, trace = traced(self.chat_client)
        obs = AIObservabilityService(self.session)
        started = time.perf_counter()

        def elapsed() -> int:
            return int((time.perf_counter() - started) * 1000)

        async def record(outcome: str, question: str, **kwargs):
            return await obs.record_interaction(
                organization_id=org_id, user_id=user.id, kind="nl_sql", dataset_id=dataset.id,
                question=question, outcome=outcome, trace=trace, total_latency_ms=elapsed(), **kwargs,
            )

        try:
            plan = await run_in_threadpool(self._plan, client, columns, history, text)
        except AIQuotaExceededError as exc:
            await record("rate_limited", text, error_message=str(exc))
            return assistant("error", str(exc))
        except ValueError:
            # The planner's answer wasn't usable: treat the message as a plain question.
            plan = {"intent": "question", "question": text}
        except Exception as exc:  # noqa: BLE001 - shown to the user as a retryable error
            logger.exception("Chat planning failed")
            await record("error", text, error_message=f"{type(exc).__name__}: {exc}"[:2000])
            return assistant("error", "Something went wrong while reading your message. Try again.")

        if plan["intent"] == "reply":
            message = str(plan.get("message") or "I can answer questions about this dataset or clean it up.")
            await record("answered", text, answer=message)
            return assistant("reply", message)

        if plan["intent"] == "change":
            return await self._propose_change(plan, df, text, assistant, record)

        question = str(plan.get("question") or text)
        try:
            result = await run_in_threadpool(AiService(client).ask, df, columns, question)
        except AIQuotaExceededError as exc:
            await record("rate_limited", question, error_message=str(exc))
            return assistant("error", str(exc))
        except Exception as exc:  # noqa: BLE001
            logger.exception("Chat question failed")
            await record("error", question, error_message=f"{type(exc).__name__}: {exc}"[:2000])
            return assistant("error", "Something went wrong while answering. Try again.")

        checks, grounding = evaluate_nl_sql(result)
        sql = result.get("validated_sql") or result.get("generated_sql")
        if result.get("sql_rejected"):
            interaction = await record("sql_rejected", question, generated_sql=sql, error_message=result.get("rejection_reason"), checks=checks)
            return assistant(
                "error",
                "I couldn't turn that into a safe query on this dataset. Try naming the columns you mean.",
                {"sql": sql, "reason": result.get("rejection_reason"), "question": question},
                interaction_id=interaction.id,
            )
        if result.get("execution_failed"):
            interaction = await record("execution_failed", question, generated_sql=sql, error_message=result.get("execution_error"), checks=checks)
            return assistant(
                "error",
                "The query I wrote failed on this data. Try rephrasing the question.",
                {"sql": sql, "reason": result.get("execution_error"), "question": question},
                interaction_id=interaction.id,
            )

        rows = result.get("rows") or []
        interaction = await record(
            "answered", question, answer=result.get("explanation"), generated_sql=sql, checks=checks, grounding=grounding
        )
        return assistant(
            "answer",
            result.get("explanation") or "",
            {
                "question": question,
                "sql": sql,
                "columns": result.get("columns") or [],
                "rows": rows[:MAX_STORED_ROWS],
                "row_count": result.get("row_count") or 0,
                "truncated": len(rows) > MAX_STORED_ROWS,
                "checks": checks,
                "grounding": grounding,
            },
            interaction_id=interaction.id,
        )

    def _plan(self, client: ChatClient, columns: list[dict], history: list[dict], text: str) -> dict:
        with llm_purpose("chat.plan"):
            raw = client.complete(build_chat_planner_prompt(columns), build_chat_planner_user_prompt(history, text))
        return parse_planner_output(raw)

    async def _propose_change(self, plan: dict, df: pd.DataFrame, text: str, assistant, record) -> ChatMessage:
        steps = []
        for step in plan.get("steps") or []:
            if not isinstance(step, dict) or step.get("type") not in ALLOWED_CHANGE_STEPS:
                await record("sql_rejected", text, error_message=f"Unsupported step: {step!r}"[:2000])
                return assistant(
                    "reply",
                    "I can't make that change here. I can remove duplicates, keep or remove rows that match "
                    "a condition, fill missing values, convert a column's type, rename columns, or tidy text.",
                )
            params = step.get("params") if isinstance(step.get("params"), dict) else {}
            steps.append({"type": step["type"], "params": params})
        if not steps:
            await record("answered", text, answer="No change needed")
            return assistant("reply", "I couldn't tell what to change. Say which rows or columns, for example: remove rows where city is empty.")

        try:
            result_df, summaries = await run_in_threadpool(apply_steps, df, steps)
        except (InvalidTransformationError, KeyError, TypeError, ValueError) as exc:
            await record("execution_failed", text, error_message=str(exc)[:2000])
            return assistant("error", f"I couldn't prepare that change: {exc}")

        summary = str(plan.get("summary") or "; ".join(summaries))
        await record("answered", text, answer=summary)
        preview = result_df.head(PREVIEW_ROWS)
        return assistant(
            "change",
            summary,
            {
                "steps": steps,
                "step_summaries": summaries,
                "row_count_before": len(df),
                "row_count_after": len(result_df),
                "column_count_before": len(df.columns),
                "column_count_after": len(result_df.columns),
                "preview_columns": [str(c) for c in preview.columns],
                "preview_rows": preview.to_dict(orient="records"),
            },
            status="proposed",
        )

    # ---------- acting on a proposed change ----------

    async def get_message(self, org_id: uuid.UUID, message_id: uuid.UUID, user: User) -> tuple[ChatConversation, ChatMessage]:
        row = (
            await self.session.execute(
                select(ChatMessage, ChatConversation)
                .join(ChatConversation, ChatMessage.conversation_id == ChatConversation.id)
                .where(
                    ChatMessage.id == message_id,
                    ChatConversation.organization_id == org_id,
                    ChatConversation.user_id == user.id,
                )
            )
        ).first()
        if row is None:
            raise ChatNotFound("Message not found")
        return row[1], row[0]

    async def apply(self, org_id: uuid.UUID, dataset: Dataset, message: ChatMessage, user: User):
        if message.kind != "change" or message.status != "proposed":
            raise ChatActionError("This change was already applied or cancelled.")
        try:
            new_dataset, history = await EtlService(self.session).apply(
                dataset, org_id, user.id, message.data["steps"], f"{dataset.name} (cleaned)"
            )
        except InvalidTransformationError as exc:
            raise ChatActionError(f"The change no longer fits this dataset: {exc}") from exc
        message.status = "applied"
        message.data = {
            **message.data,
            "result_dataset_id": str(new_dataset.id),
            "result_dataset_name": new_dataset.name,
            "transformation_history_id": str(history.id),
        }
        await self.session.commit()
        return new_dataset, history

    async def cancel(self, message: ChatMessage) -> None:
        if message.kind != "change" or message.status != "proposed":
            raise ChatActionError("This change was already applied or cancelled.")
        message.status = "cancelled"
        await self.session.commit()


def build_suggestions(dataset: Dataset, df: pd.DataFrame) -> list[dict]:
    """Starter prompts built from this dataset's real columns. No LLM call."""
    cols = list(dataset.columns)
    numeric = [c.name for c in cols if c.inferred_type in {"integer", "float"}]
    text_cols = [c.name for c in cols if c.inferred_type == "string" and 1 < (c.unique_count or 0) <= 50]
    dates = [c.name for c in cols if c.inferred_type == "datetime"]
    suggestions: list[dict] = []

    duplicates = int(df.duplicated().sum())
    if duplicates:
        suggestions.append({"text": "Remove duplicate rows", "hint": f"{duplicates} found", "kind": "change"})
    missing = df.isna().sum()
    worst = missing[missing > 0].sort_values(ascending=False)
    if not worst.empty:
        column = str(worst.index[0])
        strategy = "median" if column in numeric else "most common value"
        suggestions.append(
            {"text": f"Fill missing {column} values with the {strategy}", "hint": f"{int(worst.iloc[0])} missing", "kind": "change"}
        )
    if numeric and text_cols:
        suggestions.append({"text": f"Top 5 {text_cols[0]} by total {numeric[0]}", "hint": None, "kind": "question"})
    if numeric and dates:
        suggestions.append({"text": f"Total {numeric[0]} by month", "hint": None, "kind": "question"})
    if numeric:
        suggestions.append({"text": f"What is the total and average {numeric[0]}?", "hint": None, "kind": "question"})
    if missing.sum() and len(suggestions) < 6:
        suggestions.append({"text": "Which columns have missing values?", "hint": None, "kind": "question"})
    if not suggestions:
        suggestions.append({"text": "Summarize this dataset", "hint": None, "kind": "question"})
    return suggestions[:6]
