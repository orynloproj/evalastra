from enum import Enum


class Role(str, Enum):
    PLATFORM_ADMIN = "platform_admin"
    ORGANIZATION_ADMIN = "organization_admin"
    TEAM_ADMIN = "team_admin"
    AGENT_OWNER = "agent_owner"
    DEVELOPER = "developer"
    REVIEWER = "reviewer"
    VIEWER = "viewer"


ALL_TEAM_ROLES = {
    Role.PLATFORM_ADMIN,
    Role.ORGANIZATION_ADMIN,
    Role.TEAM_ADMIN,
    Role.AGENT_OWNER,
    Role.DEVELOPER,
    Role.REVIEWER,
    Role.VIEWER,
}

TEAM_MEMBER_ROLES = {
    Role.TEAM_ADMIN,
    Role.AGENT_OWNER,
    Role.DEVELOPER,
    Role.REVIEWER,
    Role.VIEWER,
}

PERMISSIONS: dict[str, set[Role]] = {
    "team:read": set(ALL_TEAM_ROLES),
    "team:create": {Role.PLATFORM_ADMIN, Role.ORGANIZATION_ADMIN},
    "team:update": {Role.PLATFORM_ADMIN, Role.ORGANIZATION_ADMIN, Role.TEAM_ADMIN},
    "members:read": set(ALL_TEAM_ROLES),
    "members:manage": {Role.PLATFORM_ADMIN, Role.ORGANIZATION_ADMIN, Role.TEAM_ADMIN},
    "agents:read": set(ALL_TEAM_ROLES),
    "agents:write": {
        Role.PLATFORM_ADMIN,
        Role.ORGANIZATION_ADMIN,
        Role.TEAM_ADMIN,
        Role.AGENT_OWNER,
    },
    "suites:read": set(ALL_TEAM_ROLES),
    "suites:write": {
        Role.PLATFORM_ADMIN,
        Role.ORGANIZATION_ADMIN,
        Role.TEAM_ADMIN,
        Role.AGENT_OWNER,
        Role.DEVELOPER,
    },
    "evaluations:read": set(ALL_TEAM_ROLES),
    "evaluations:run": {
        Role.PLATFORM_ADMIN,
        Role.ORGANIZATION_ADMIN,
        Role.TEAM_ADMIN,
        Role.AGENT_OWNER,
        Role.DEVELOPER,
    },
    "hitl:read": set(ALL_TEAM_ROLES),
    "hitl:decide": {
        Role.PLATFORM_ADMIN,
        Role.ORGANIZATION_ADMIN,
        Role.TEAM_ADMIN,
        Role.REVIEWER,
        Role.AGENT_OWNER,
    },
    "reports:read": set(ALL_TEAM_ROLES),
    "annotations:write": {
        Role.PLATFORM_ADMIN,
        Role.ORGANIZATION_ADMIN,
        Role.TEAM_ADMIN,
        Role.REVIEWER,
        Role.AGENT_OWNER,
        Role.DEVELOPER,
    },
    "evaluators:read": set(ALL_TEAM_ROLES),
    "evaluators:write": {
        Role.PLATFORM_ADMIN,
        Role.ORGANIZATION_ADMIN,
        Role.TEAM_ADMIN,
        Role.AGENT_OWNER,
    },
    "settings:write": {Role.PLATFORM_ADMIN, Role.ORGANIZATION_ADMIN, Role.TEAM_ADMIN},
    "integrations:write": {Role.PLATFORM_ADMIN, Role.ORGANIZATION_ADMIN, Role.TEAM_ADMIN},
    "org:read": set(ALL_TEAM_ROLES),
    "org:write": {Role.PLATFORM_ADMIN, Role.ORGANIZATION_ADMIN},
}


def role_allows(role: str, permission: str) -> bool:
    allowed = PERMISSIONS.get(permission, set())
    try:
        return Role(role) in allowed
    except ValueError:
        return False
