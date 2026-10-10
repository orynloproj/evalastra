from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import apply_tenant, get_db
from app.core.errors import AppError
from app.core.permissions import role_allows
from app.core.security import decode_jwt
from app.models import OrganizationMembership, Team, TeamMembership, User

bearer = HTTPBearer(auto_error=False)


@dataclass
class TeamContext:
    session: AsyncSession
    user: User
    team_id: UUID
    role: str


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    if credentials is None:
        raise AppError("unauthorized", "Authentication is required", 401)
    try:
        payload = decode_jwt(credentials.credentials, "access")
        user_id = UUID(payload["sub"])
    except (ValueError, KeyError) as exc:
        raise AppError("unauthorized", "Authentication is required", 401) from exc
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise AppError("unauthorized", "Authentication is required", 401)
    return user


async def resolve_role(session: AsyncSession, user: User, team_id: UUID) -> str | None:
    if user.is_platform_admin:
        team = await session.get(Team, team_id)
        if team is None:
            return None
        membership = await session.scalar(
            select(TeamMembership).where(
                TeamMembership.team_id == team_id,
                TeamMembership.user_id == user.id,
            )
        )
        return membership.role if membership else "platform_admin"
    membership = await session.scalar(
        select(TeamMembership).where(
            TeamMembership.team_id == team_id,
            TeamMembership.user_id == user.id,
        )
    )
    if membership:
        return membership.role
    team = await session.get(Team, team_id)
    if team is None:
        return None
    org_membership = await session.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == team.organization_id,
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.role == "organization_admin",
        )
    )
    if org_membership:
        return "organization_admin"
    return None


def require_team(permission: str):
    async def dependency(
        team_id: UUID,
        user: Annotated[User, Depends(get_current_user)],
        session: Annotated[AsyncSession, Depends(get_db)],
    ) -> TeamContext:
        await apply_tenant(session, user.id, team_id)
        role = await resolve_role(session, user, team_id)
        if role is None or not role_allows(role, permission):
            raise AppError("forbidden", "You do not have access to this team resource", 403)
        return TeamContext(session=session, user=user, team_id=team_id, role=role)

    return dependency
