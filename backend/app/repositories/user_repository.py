"""User repository for account retrieval and token revocation."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import RevokedToken
from app.models.user import User
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    def __init__(self, session: AsyncSession):
        super().__init__(User, session)

    async def get_by_email(self, email: str) -> User | None:
        query = select(User).where(User.email == email.lower().strip())
        result = await self.session.execute(query)
        return result.scalars().first()

    async def list_agents(self) -> Sequence[User]:
        query = select(User).where(User.is_active.is_(True)).order_by(User.name)
        result = await self.session.execute(query)
        return result.scalars().all()

    async def is_token_revoked(self, jti: str) -> bool:
        query = select(RevokedToken).where(RevokedToken.jti == jti)
        result = await self.session.execute(query)
        return result.scalars().first() is not None

    async def revoke_token(self, jti: str, expires_at: datetime) -> None:
        revoked = RevokedToken(jti=jti, expires_at=expires_at)
        self.session.add(revoked)
        await self.session.flush()
