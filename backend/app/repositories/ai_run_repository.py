"""Repository for logging AI execution runs, latency, tokens and costs."""

import uuid
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ai_run import AIRun, AIRunStatus
from app.repositories.base import BaseRepository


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
        # Gemini 1.5/2.0 Flash pricing approx: $0.075 per 1M input tokens, $0.30 per 1M output tokens
        # Convert to estimated cost in USD
        input_cost = (Decimal(input_token_count) / Decimal(1_000_000)) * Decimal("0.075")
        output_cost = (Decimal(output_token_count) / Decimal(1_000_000)) * Decimal("0.30")
        total_cost = round(input_cost + output_cost, 5)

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
