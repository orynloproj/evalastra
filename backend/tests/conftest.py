import asyncio
import os

os.environ.setdefault("EVAL_EXECUTOR", "inline")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://agenteval_app:app@localhost:5433/agenteval")
os.environ.setdefault(
    "MIGRATION_DATABASE_URL",
    "postgresql+asyncpg://agenteval_migrator:migrator@localhost:5433/agenteval",
)
os.environ.setdefault("SECRET_ENCRYPTION_KEY", "57tOu0TvgEUr9My0HhvAxKRvvCcFufq2QO-Y0IhYyWI=")
os.environ.setdefault("JWT_SECRET", "dev-only-change-me-agenteval-jwt-secret-32b")
os.environ.setdefault("SEED_DEMO", "false")

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.core.db import admin_engine as app_admin_engine
from app.core.rls import policy_sql, split_sql
from app.models import Base


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture(scope="session")
def database():
    settings = get_settings()

    async def prepare() -> None:
        admin = create_async_engine(settings.migration_database_url)
        try:
            async with admin.begin() as conn:
                await conn.execute(text("SELECT 1"))
        except Exception as exc:  # noqa: BLE001
            await admin.dispose()
            pytest.skip(f"PostgreSQL is not available: {exc}")
        async with admin.connect() as conn:
            autocommit = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await autocommit.execute(
                text(
                    """
                    DO $$
                    BEGIN
                      IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agenteval_app') THEN
                        CREATE ROLE agenteval_app LOGIN PASSWORD 'app' NOBYPASSRLS;
                      END IF;
                    END
                    $$;
                    """
                )
            )
            await autocommit.execute(text("GRANT CONNECT ON DATABASE agenteval TO agenteval_app"))
            await autocommit.execute(text("GRANT USAGE ON SCHEMA public TO agenteval_app"))
        async with admin.begin() as conn:
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
            await conn.execute(text("GRANT ALL ON SCHEMA public TO agenteval_migrator"))
            await conn.execute(text("GRANT USAGE ON SCHEMA public TO agenteval_app"))
            await conn.run_sync(Base.metadata.create_all)
            for statement in split_sql(policy_sql()):
                await conn.execute(text(statement))
        await admin.dispose()

    _run(prepare())
    yield
    async def cleanup() -> None:
        admin = create_async_engine(settings.migration_database_url)
        async with admin.begin() as conn:
            await conn.execute(text("DROP SCHEMA public CASCADE"))
            await conn.execute(text("CREATE SCHEMA public"))
        await admin.dispose()

    _run(cleanup())


@pytest.fixture
async def admin_engine(database):
    async with app_admin_engine.begin() as conn:
        await conn.execute(
            text(
                """
                DO $$
                DECLARE row text;
                BEGIN
                  FOR row IN SELECT tablename FROM pg_tables WHERE schemaname = 'public'
                  LOOP
                    EXECUTE format('TRUNCATE TABLE %I CASCADE', row);
                  END LOOP;
                END $$;
                """
            )
        )
    yield app_admin_engine
