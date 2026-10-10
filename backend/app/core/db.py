from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

settings = get_settings()
_pool: dict = {"poolclass": NullPool} if "pytest" in sys.modules else {}

engine = create_async_engine(settings.database_url, pool_pre_ping=True, **_pool)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

admin_engine = create_async_engine(settings.migration_database_url, pool_pre_ping=True, **_pool)
AdminSessionLocal = async_sessionmaker(admin_engine, expire_on_commit=False, class_=AsyncSession)


async def apply_tenant(session: AsyncSession, user_id: UUID, team_id: UUID | None) -> None:
    await session.execute(
        text("SELECT set_config('app.user_id', :uid, true)"),
        {"uid": str(user_id)},
    )
    await session.execute(
        text("SELECT set_config('app.team_id', :tid, true)"),
        {"tid": str(team_id) if team_id else ""},
    )


@asynccontextmanager
async def session_scope(
    user_id: UUID | None = None,
    team_id: UUID | None = None,
    *,
    admin: bool = False,
) -> AsyncIterator[AsyncSession]:
    factory = AdminSessionLocal if admin else SessionLocal
    async with factory() as session:
        try:
            if user_id is not None:
                await apply_tenant(session, user_id, team_id)
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
