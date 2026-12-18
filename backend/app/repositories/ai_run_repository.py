"""Repository for logging AI execution runs, latency, tokens and costs."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ai_run import AIRun, AIRunStatus
from app.models.conversation import Conversation
from app.repositories.base import BaseRepository


# Approximate USD cost per 1M tokens: (input_per_1m, output_per_1m)
MODEL_PRICING_PER_1M: dict[str, tuple[Decimal, Decimal]] = {
    "gemini": (Decimal("0.075"), Decimal("0.30")),
    "claude-sonnet": (Decimal("3.00"), Decimal("15.00")),
    "claude-haiku": (Decimal("0.80"), Decimal("4.00")),
    "claude-opus": (Decimal("15.00"), Decimal("75.00")),
    "gpt-4o-mini": (Decimal("0.15"), Decimal("0.60")),
    "gpt-4o": (Decimal("2.50"), Decimal("10.00")),
    "gpt-4.1-mini": (Decimal("0.40"), Decimal("1.60")),
    "gpt-4.1": (Decimal("2.00"), Decimal("8.00")),
}


def _estimate_model_cost(model: str, input_tokens: int, output_tokens: int) -> Decimal:
    m = (model or "").lower()
    in_rate, out_rate = Decimal("0.075"), Decimal("0.30")
    for prefix, rates in MODEL_PRICING_PER_1M.items():
        if prefix in m:
            in_rate, out_rate = rates
            break
    input_cost = (Decimal(input_tokens) / Decimal(1_000_000)) * in_rate
    output_cost = (Decimal(output_tokens) / Decimal(1_000_000)) * out_rate
    return round(input_cost + output_cost, 5)


class AIRunRepository(BaseRepository[AIRun]):
    def __init__(self, session: AsyncSession):
        super().__init__(AIRun, session)

    async def record_run(
        self,
        model: str,
        conversation_id: uuid.UUID | None = None,
        input_token_count: int = 0,
        output_token_count: int = 0,
        latency: float = 0.0,
        status: AIRunStatus = AIRunStatus.SUCCESS,
        error: str | None = None,
    ) -> AIRun:
        total_cost = _estimate_model_cost(model, input_token_count, output_token_count)

        run = AIRun(
            conversation_id=conversation_id,
            model=model,
            input_token_count=input_token_count,
            output_token_count=output_token_count,
            estimated_cost=total_cost,
            latency=round(latency, 3),
            status=status,
            error=error,
        )
        self.session.add(run)
        await self.session.flush()
        return run

    async def count_org_runs_since(
        self,
        organization_id: uuid.UUID,
        since: datetime,
    ) -> int:
        """Count successful AI runs for an organization since a UTC timestamp."""
        stmt = (
            select(func.count(AIRun.id))
            .join(Conversation, AIRun.conversation_id == Conversation.id)
            .where(
                Conversation.organization_id == organization_id,
                AIRun.status == AIRunStatus.SUCCESS,
                AIRun.created_at >= since,
            )
        )
        return int((await self.session.execute(stmt)).scalar() or 0)
