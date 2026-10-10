import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import apply_tenant
from app.core.errors import AppError
from app.core.permissions import TEAM_MEMBER_ROLES, Role
from app.core.security import (
    decode_jwt,
    encode_jwt,
    hash_password,
    hash_token,
    new_token,
    verify_password,
)
from app.models import (
    AuditEvent,
    Invitation,
    Organization,
    OrganizationMembership,
    RefreshToken,
    Team,
    TeamMembership,
    User,
)


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "team"


async def login(session: AsyncSession, email: str, password: str) -> dict:
    user = await session.scalar(select(User).where(User.email == email.lower()))
    if user is None or not verify_password(user.password_hash, password):
        raise AppError("invalid_credentials", "Email or password is incorrect", 401)
    if not user.is_active:
        raise AppError("inactive_user", "This user is inactive", 403)
    return await issue_tokens(session, user)


async def issue_tokens(session: AsyncSession, user: User) -> dict:
    settings = get_settings()
    access = encode_jwt(user.id, "access", timedelta(minutes=settings.access_token_minutes))
    raw_refresh = new_token()
    session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_days),
        )
    )
    return {
        "access_token": access,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
    }


async def rotate_refresh(session: AsyncSession, raw_token: str) -> dict:
    try:
        decode_jwt(raw_token, "refresh") if False else None
    except ValueError:
        pass
    token_hash = hash_token(raw_token)
    row = await session.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if row is None:
        raise AppError("invalid_refresh", "Refresh token is invalid", 401)
    if row.revoked_at is not None:
        await _revoke_family(session, row.user_id)
        raise AppError("refresh_reused", "Refresh token reuse was detected", 401)
    if row.expires_at < datetime.now(UTC):
        raise AppError("invalid_refresh", "Refresh token is expired", 401)
    user = await session.get(User, row.user_id)
    if user is None or not user.is_active:
        raise AppError("invalid_refresh", "Refresh token is invalid", 401)
    issued = await issue_tokens(session, user)
    await session.flush()
    new_row = await session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(issued["refresh_token"]))
    )
    row.revoked_at = datetime.now(UTC)
    row.replaced_by = new_row.id if new_row else None
    return issued


async def _revoke_family(session: AsyncSession, user_id: UUID) -> None:
    rows = (
        await session.scalars(select(RefreshToken).where(RefreshToken.user_id == user_id))
    ).all()
    now = datetime.now(UTC)
    for row in rows:
        if row.revoked_at is None:
            row.revoked_at = now


async def logout(session: AsyncSession, raw_token: str) -> None:
    row = await session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token))
    )
    if row and row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)


async def memberships_for(session: AsyncSession, user: User) -> list[dict]:
    await apply_tenant(session, user.id, None)
    teams = list((await session.scalars(select(Team).order_by(Team.name))).all())
    member_rows = (
        await session.scalars(select(TeamMembership).where(TeamMembership.user_id == user.id))
    ).all()
    by_team = {row.team_id: row.role for row in member_rows}
    org_admin = {
        row.organization_id
        for row in (
            await session.scalars(
                select(OrganizationMembership).where(OrganizationMembership.user_id == user.id)
            )
        ).all()
        if row.role == "organization_admin"
    }
    items = []
    for team in teams:
        if user.is_platform_admin:
            role = by_team.get(team.id, "platform_admin")
        elif team.id in by_team:
            role = by_team[team.id]
        elif team.organization_id in org_admin:
            role = "organization_admin"
        else:
            continue
        org = await session.get(Organization, team.organization_id)
        items.append(
            {
                "team_id": team.id,
                "team_name": team.name,
                "organization_id": team.organization_id,
                "organization_name": org.name if org else "",
                "role": role,
            }
        )
    return items


async def create_team(session: AsyncSession, user: User, name: str, organization_id: UUID, slug: str | None) -> Team:
    await apply_tenant(session, user.id, None)
    if not user.is_platform_admin:
        org_membership = await session.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == user.id,
                OrganizationMembership.role == "organization_admin",
            )
        )
        if org_membership is None:
            raise AppError("forbidden", "Only organization admins can create teams", 403)
    team = Team(
        organization_id=organization_id,
        name=name,
        slug=slug or slugify(name),
        settings={"retention_days": 90},
        is_demo=False,
    )
    session.add(team)
    await session.flush()
    await apply_tenant(session, user.id, team.id)
    session.add(TeamMembership(team_id=team.id, user_id=user.id, role=Role.TEAM_ADMIN.value))
    session.add(
        AuditEvent(
            team_id=team.id,
            actor_id=user.id,
            action="team.create",
            resource_type="team",
            resource_id=str(team.id),
            metadata_json={"name": name},
        )
    )
    return team


async def update_member(session: AsyncSession, team_id: UUID, actor: User, user_id: UUID, role: str) -> TeamMembership:
    if role not in {item.value for item in TEAM_MEMBER_ROLES}:
        raise AppError("invalid_role", "Unknown team role", 400)
    membership = await session.scalar(
        select(TeamMembership).where(TeamMembership.team_id == team_id, TeamMembership.user_id == user_id)
    )
    if membership is None:
        raise AppError("not_found", "Member not found", 404)
    membership.role = role
    session.add(
        AuditEvent(
            team_id=team_id,
            actor_id=actor.id,
            action="member.update",
            resource_type="team_membership",
            resource_id=str(user_id),
            metadata_json={"role": role},
        )
    )
    return membership


async def remove_member(session: AsyncSession, team_id: UUID, actor: User, user_id: UUID) -> None:
    membership = await session.scalar(
        select(TeamMembership).where(TeamMembership.team_id == team_id, TeamMembership.user_id == user_id)
    )
    if membership is None:
        raise AppError("not_found", "Member not found", 404)
    await session.delete(membership)
    session.add(
        AuditEvent(
            team_id=team_id,
            actor_id=actor.id,
            action="member.remove",
            resource_type="team_membership",
            resource_id=str(user_id),
            metadata_json={},
        )
    )


async def invite(session: AsyncSession, team_id: UUID, actor: User, email: str, role: str) -> tuple[Invitation, str]:
    if role not in {item.value for item in TEAM_MEMBER_ROLES}:
        raise AppError("invalid_role", "Unknown team role", 400)
    raw = new_token()
    row = Invitation(
        team_id=team_id,
        email=email.lower(),
        role=role,
        token_hash=hash_token(raw),
        invited_by=actor.id,
        status="pending",
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    session.add(row)
    return row, raw


def hash_password_for_seed(password: str) -> str:
    return hash_password(password)
