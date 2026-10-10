from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession


class TeamScopedRepository:
    def __init__(self, session: AsyncSession, team_id: UUID) -> None:
        self.session = session
        self.team_id = team_id

    def scoped(self, stmt: Select[tuple], model: type) -> Select[tuple]:
        return stmt.where(model.team_id == self.team_id)

    async def count(self, model: type) -> int:
        stmt = select(func.count()).select_from(model).where(model.team_id == self.team_id)
        return int(await self.session.scalar(stmt) or 0)
