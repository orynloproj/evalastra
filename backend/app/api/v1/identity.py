from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.rate_limit import allow
from app.api.deps import TeamContext, get_current_user, require_team
from app.core.config import get_settings
from app.core.db import apply_tenant, get_db, session_scope
from app.core.errors import AppError
from app.core.security import encrypt_secret
from app.models import Invitation, Organization, OrganizationMembership, Team, TeamMembership, User
from app.schemas.dto import (
    InvitationCreate,
    JudgeConfigIn,
    LangfuseConfigIn,
    LoginRequest,
    MemberUpdate,
    MeOut,
    OrgUpdate,
    RefreshRequest,
    TeamCreate,
    TeamSettingsUpdate,
)
from app.services.identity import (
    create_team,
    invite,
    login,
    logout,
    memberships_for,
    remove_member,
    rotate_refresh,
    update_member,
)

router = APIRouter()


@router.post("/auth/login")
async def login_route(body: LoginRequest, request: Request, session: AsyncSession = Depends(get_db)) -> dict:
    client = request.client.host if request.client else "unknown"
    if not allow(f"login:{client}", get_settings().rate_limit_login):
        raise AppError("rate_limited", "Too many login attempts", 429)
    return await login(session, body.email, body.password)


@router.post("/auth/refresh")
async def refresh_route(body: RefreshRequest, session: AsyncSession = Depends(get_db)) -> dict:
    return await rotate_refresh(session, body.refresh_token)


@router.post("/auth/logout")
async def logout_route(body: RefreshRequest, session: AsyncSession = Depends(get_db)) -> dict:
    await logout(session, body.refresh_token)
    return {"status": "ok"}


@router.get("/me", response_model=MeOut)
async def me(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "is_platform_admin": user.is_platform_admin,
        "memberships": await memberships_for(session, user),
    }


@router.get("/me/teams")
async def my_teams(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> dict:
    items = await memberships_for(session, user)
    return {"items": items, "total": len(items), "limit": len(items), "offset": 0}


@router.get("/teams")
async def list_teams(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)) -> dict:
    items = await memberships_for(session, user)
    return {"items": items, "total": len(items), "limit": len(items), "offset": 0}


@router.post("/teams", status_code=201)
async def post_team(
    body: TeamCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> dict:
    team = await create_team(session, user, body.name, body.organization_id, body.slug)
    return {"id": team.id, "name": team.name, "slug": team.slug, "organization_id": team.organization_id}


@router.get("/teams/{team_id}/members")
async def list_members(ctx: TeamContext = Depends(require_team("members:read"))) -> dict:
    rows = (
        await ctx.session.scalars(select(TeamMembership).where(TeamMembership.team_id == ctx.team_id))
    ).all()
    items = []
    for row in rows:
        member = await ctx.session.get(User, row.user_id)
        items.append(
            {
                "user_id": row.user_id,
                "email": member.email if member else "",
                "full_name": member.full_name if member else "",
                "role": row.role,
            }
        )
    return {"items": items, "total": len(items), "limit": len(items), "offset": 0}


@router.post("/teams/{team_id}/invitations", status_code=201)
async def post_invitation(
    body: InvitationCreate,
    ctx: TeamContext = Depends(require_team("members:manage")),
) -> dict:
    row, token = await invite(ctx.session, ctx.team_id, ctx.user, body.email, body.role)
    return {"id": row.id, "email": row.email, "role": row.role, "token": token, "status": row.status}


@router.get("/teams/{team_id}/invitations")
async def list_invitations(ctx: TeamContext = Depends(require_team("members:read"))) -> dict:
    rows = (
        await ctx.session.scalars(select(Invitation).where(Invitation.team_id == ctx.team_id))
    ).all()
    items = [
        {"id": row.id, "email": row.email, "role": row.role, "status": row.status, "expires_at": row.expires_at}
        for row in rows
    ]
    return {"items": items, "total": len(items), "limit": len(items), "offset": 0}


@router.patch("/teams/{team_id}/members/{user_id}")
async def patch_member(
    user_id: UUID,
    body: MemberUpdate,
    ctx: TeamContext = Depends(require_team("members:manage")),
) -> dict:
    row = await update_member(ctx.session, ctx.team_id, ctx.user, user_id, body.role)
    return {"user_id": row.user_id, "role": row.role}


@router.delete("/teams/{team_id}/members/{user_id}")
async def delete_member(user_id: UUID, ctx: TeamContext = Depends(require_team("members:manage"))) -> dict:
    await remove_member(ctx.session, ctx.team_id, ctx.user, user_id)
    return {"status": "removed"}


@router.post("/invitations/accept")
async def accept_invitation(body: dict) -> dict:
    from app.core.security import hash_password, hash_token

    token = body.get("token")
    if not token:
        raise AppError("invalid_invitation", "Invitation token is required", 400)
    async with session_scope(admin=True) as session:
        row = await session.scalar(select(Invitation).where(Invitation.token_hash == hash_token(token)))
        if row is None or row.status != "pending":
            raise AppError("invalid_invitation", "Invitation is not valid", 400)
        user = await session.scalar(select(User).where(User.email == row.email))
        if user is None:
            if not body.get("password") or not body.get("full_name"):
                raise AppError("invalid_invitation", "Name and password are required for a new user", 400)
            user = User(
                email=row.email,
                full_name=body["full_name"],
                password_hash=hash_password(body["password"]),
            )
            session.add(user)
            await session.flush()
        existing = await session.scalar(
            select(TeamMembership).where(TeamMembership.team_id == row.team_id, TeamMembership.user_id == user.id)
        )
        if existing is None:
            session.add(TeamMembership(team_id=row.team_id, user_id=user.id, role=row.role))
        row.status = "accepted"
        return {"status": "accepted", "team_id": row.team_id, "user_id": user.id}


@router.get("/organizations/{organization_id}")
async def get_org(
    organization_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> dict:
    await apply_tenant(session, user.id, None)
    org = await session.get(Organization, organization_id)
    if org is None:
        raise AppError("not_found", "Organization not found", 404)
    return {"id": org.id, "name": org.name, "slug": org.slug, "settings": org.settings, "is_demo": org.is_demo}


@router.patch("/organizations/{organization_id}")
async def patch_org(
    organization_id: UUID,
    body: OrgUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> dict:
    await apply_tenant(session, user.id, None)
    if not user.is_platform_admin:
        membership = await session.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == user.id,
                OrganizationMembership.role == "organization_admin",
            )
        )
        if membership is None:
            raise AppError("forbidden", "Organization admin access is required", 403)
    org = await session.get(Organization, organization_id)
    if org is None:
        raise AppError("not_found", "Organization not found", 404)
    if body.name:
        org.name = body.name
    if body.settings is not None:
        org.settings = body.settings
    return {"id": org.id, "name": org.name, "settings": org.settings}


@router.get("/teams/{team_id}/settings")
async def get_settings_route(ctx: TeamContext = Depends(require_team("team:read"))) -> dict:
    team = await ctx.session.get(Team, ctx.team_id)
    if team is None:
        raise AppError("not_found", "Team not found", 404)
    settings = dict(team.settings or {})
    llm = dict(settings.get("llm") or {})
    if llm.get("api_key"):
        llm["api_key_configured"] = True
        llm.pop("api_key", None)
    settings["llm"] = llm
    return {"id": team.id, "name": team.name, "settings": settings}


@router.patch("/teams/{team_id}/settings")
async def patch_settings(
    body: TeamSettingsUpdate,
    ctx: TeamContext = Depends(require_team("settings:write")),
) -> dict:
    team = await ctx.session.get(Team, ctx.team_id)
    if team is None:
        raise AppError("not_found", "Team not found", 404)
    merged = dict(team.settings or {})
    merged.update(body.settings)
    team.settings = merged
    return {"id": team.id, "settings": team.settings}


@router.put("/teams/{team_id}/integrations/judge")
async def put_judge(body: JudgeConfigIn, ctx: TeamContext = Depends(require_team("integrations:write"))) -> dict:
    team = await ctx.session.get(Team, ctx.team_id)
    if team is None:
        raise AppError("not_found", "Team not found", 404)
    settings = dict(team.settings or {})
    llm = dict(settings.get("llm") or {})
    if body.base_url is not None:
        llm["base_url"] = body.base_url
    if body.model is not None:
        llm["model"] = body.model
    if body.api_key:
        llm["api_key"] = body.api_key
    settings["llm"] = llm
    team.settings = settings
    return {"status": "saved", "model": llm.get("model"), "api_key_configured": bool(llm.get("api_key"))}


@router.get("/teams/{team_id}/integrations/langfuse")
async def get_langfuse(ctx: TeamContext = Depends(require_team("team:read"))) -> dict:
    from app.models import LangfuseTeamConfig

    row = await ctx.session.scalar(
        select(LangfuseTeamConfig).where(LangfuseTeamConfig.team_id == ctx.team_id)
    )
    from app.models import OutboxEvent

    pending = int(
        await ctx.session.scalar(
            select(func.count())
            .select_from(OutboxEvent)
            .where(OutboxEvent.team_id == ctx.team_id, OutboxEvent.status == "pending")
        )
        or 0
    )
    if row is None:
        return {
            "enabled": False,
            "configured": False,
            "sync": "local",
            "mode": "push_only",
            "description": "Exports Evalastra results to Langfuse. Agent traces are pulled from each agent's Langfuse config.",
            "outbox_pending": pending,
        }
    return {
        "enabled": row.enabled,
        "configured": bool(row.public_key and row.secret_ciphertext),
        "host": row.host,
        "project_name": row.project_name,
        "public_key": row.public_key,
        "last_sync_at": row.last_sync_at,
        "last_error": row.last_error,
        "secret_configured": bool(row.secret_ciphertext),
        "mode": "push_only",
        "description": "Exports Evalastra results to Langfuse. Agent traces are pulled from each agent's Langfuse config.",
        "outbox_pending": pending,
    }


@router.put("/teams/{team_id}/integrations/langfuse")
async def put_langfuse(
    body: LangfuseConfigIn,
    ctx: TeamContext = Depends(require_team("integrations:write")),
) -> dict:
    from app.models import LangfuseTeamConfig

    row = await ctx.session.scalar(
        select(LangfuseTeamConfig).where(LangfuseTeamConfig.team_id == ctx.team_id)
    )
    if row is None:
        row = LangfuseTeamConfig(team_id=ctx.team_id)
        ctx.session.add(row)
    row.host = body.host
    row.public_key = body.public_key
    row.project_name = body.project_name
    row.enabled = body.enabled
    if body.secret_key:
        row.secret_ciphertext = encrypt_secret(body.secret_key)
    return {"status": "saved", "enabled": row.enabled, "secret_configured": bool(row.secret_ciphertext)}
