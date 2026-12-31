"""PostgreSQL row-level security policies for team-owned tables.

Policies call SECURITY DEFINER helpers so they can read membership tables
without recursive RLS. Transaction-local settings app.user_id and app.team_id
are set by the API and workers and cleared when the transaction ends.
"""

TEAM_TABLES = [
    "agents",
    "agent_versions",
    "datasets",
    "dataset_versions",
    "test_cases",
    "test_turns",
    "test_suites",
    "suite_versions",
    "suite_dataset_links",
    "evaluators",
    "evaluator_versions",
    "team_evaluator_configs",
    "evaluation_runs",
    "case_executions",
    "turn_executions",
    "evaluation_results",
    "hitl_interactions",
    "hitl_decisions",
    "reports",
    "annotations",
    "langfuse_team_configs",
    "outbox_events",
    "experiments",
    "online_eval_cursors",
    "online_trace_evaluations",
    "feedback_events",
    "dataset_slices",
    "eval_plans",
]

RLS_SQL = r"""
CREATE OR REPLACE FUNCTION app_can_access_team(tid uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
SET row_security = off
AS $$
  SELECT tid IS NOT NULL AND (
    EXISTS (
      SELECT 1 FROM users u
      WHERE u.id = NULLIF(current_setting('app.user_id', true), '')::uuid
        AND u.is_platform_admin
    )
    OR EXISTS (
      SELECT 1 FROM team_memberships m
      WHERE m.team_id = tid
        AND m.user_id = NULLIF(current_setting('app.user_id', true), '')::uuid
    )
    OR EXISTS (
      SELECT 1 FROM teams t
      JOIN organization_memberships om ON om.organization_id = t.organization_id
      WHERE t.id = tid
        AND om.user_id = NULLIF(current_setting('app.user_id', true), '')::uuid
        AND om.role = 'organization_admin'
    )
  );
$$;

CREATE OR REPLACE FUNCTION app_is_org_admin(oid uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
SET row_security = off
AS $$
  SELECT EXISTS (
    SELECT 1 FROM users u
    WHERE u.id = NULLIF(current_setting('app.user_id', true), '')::uuid
      AND u.is_platform_admin
  )
  OR EXISTS (
    SELECT 1 FROM organization_memberships om
    WHERE om.organization_id = oid
      AND om.user_id = NULLIF(current_setting('app.user_id', true), '')::uuid
      AND om.role = 'organization_admin'
  );
$$;

REVOKE ALL ON FUNCTION app_can_access_team(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION app_is_org_admin(uuid) FROM PUBLIC;
"""


def split_sql(sql: str) -> list[str]:
    parts: list[str] = []
    current: list[str] = []
    in_dollar = False
    index = 0
    while index < len(sql):
        if sql.startswith("$$", index):
            in_dollar = not in_dollar
            current.append("$$")
            index += 2
            continue
        char = sql[index]
        if char == ";" and not in_dollar:
            statement = "".join(current).strip()
            if statement:
                parts.append(statement)
            current = []
            index += 1
            continue
        current.append(char)
        index += 1
    tail = "".join(current).strip()
    if tail:
        parts.append(tail)
    return parts


def policy_sql() -> str:
    statements = [RLS_SQL]
    for table in TEAM_TABLES:
        statements.append(
            f"""
ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON {table};
CREATE POLICY tenant_isolation ON {table}
  USING (
    team_id = NULLIF(current_setting('app.team_id', true), '')::uuid
    AND app_can_access_team(team_id)
  )
  WITH CHECK (
    team_id = NULLIF(current_setting('app.team_id', true), '')::uuid
    AND app_can_access_team(team_id)
  );
"""
        )
    statements.append(
        """
ALTER TABLE teams ENABLE ROW LEVEL SECURITY;
ALTER TABLE teams FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS team_select ON teams;
DROP POLICY IF EXISTS team_write ON teams;
CREATE POLICY team_select ON teams
  FOR SELECT
  USING (app_can_access_team(id));
CREATE POLICY team_write ON teams
  FOR ALL
  USING (app_is_org_admin(organization_id))
  WITH CHECK (app_is_org_admin(organization_id));

ALTER TABLE team_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_memberships FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS membership_select ON team_memberships;
DROP POLICY IF EXISTS membership_write ON team_memberships;
CREATE POLICY membership_select ON team_memberships
  FOR SELECT
  USING (
    user_id = NULLIF(current_setting('app.user_id', true), '')::uuid
    OR app_can_access_team(team_id)
  );
CREATE POLICY membership_write ON team_memberships
  FOR ALL
  USING (app_can_access_team(team_id))
  WITH CHECK (app_can_access_team(team_id));

ALTER TABLE organization_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_memberships FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS org_membership_select ON organization_memberships;
DROP POLICY IF EXISTS org_membership_write ON organization_memberships;
CREATE POLICY org_membership_select ON organization_memberships
  FOR SELECT
  USING (
    user_id = NULLIF(current_setting('app.user_id', true), '')::uuid
    OR app_is_org_admin(organization_id)
  );
CREATE POLICY org_membership_write ON organization_memberships
  FOR ALL
  USING (app_is_org_admin(organization_id))
  WITH CHECK (app_is_org_admin(organization_id));

ALTER TABLE invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE invitations FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS invitation_isolation ON invitations;
CREATE POLICY invitation_isolation ON invitations
  USING (
    team_id = NULLIF(current_setting('app.team_id', true), '')::uuid
    AND app_can_access_team(team_id)
  )
  WITH CHECK (
    team_id = NULLIF(current_setting('app.team_id', true), '')::uuid
    AND app_can_access_team(team_id)
  );

ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_events FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS audit_isolation ON audit_events;
CREATE POLICY audit_isolation ON audit_events
  USING (
    (
      team_id = NULLIF(current_setting('app.team_id', true), '')::uuid
      AND app_can_access_team(team_id)
    )
    OR (
      team_id IS NULL
      AND actor_id = NULLIF(current_setting('app.user_id', true), '')::uuid
    )
  )
  WITH CHECK (
    (
      team_id = NULLIF(current_setting('app.team_id', true), '')::uuid
      AND app_can_access_team(team_id)
    )
    OR (
      team_id IS NULL
      AND actor_id = NULLIF(current_setting('app.user_id', true), '')::uuid
    )
  );

ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE organizations FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS organization_select ON organizations;
DROP POLICY IF EXISTS organization_write ON organizations;
CREATE POLICY organization_select ON organizations
  FOR SELECT
  USING (
    EXISTS (
      SELECT 1 FROM users u
      WHERE u.id = NULLIF(current_setting('app.user_id', true), '')::uuid
        AND u.is_platform_admin
    )
    OR app_is_org_admin(id)
    OR EXISTS (
      SELECT 1 FROM teams t
      WHERE t.organization_id = organizations.id
        AND app_can_access_team(t.id)
    )
  );
CREATE POLICY organization_write ON organizations
  FOR ALL
  USING (
    EXISTS (
      SELECT 1 FROM users u
      WHERE u.id = NULLIF(current_setting('app.user_id', true), '')::uuid
        AND u.is_platform_admin
    )
  )
  WITH CHECK (
    EXISTS (
      SELECT 1 FROM users u
      WHERE u.id = NULLIF(current_setting('app.user_id', true), '')::uuid
        AND u.is_platform_admin
    )
  );
"""
    )
    statements.append(
        """
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'evalastra_app') THEN
    GRANT USAGE ON SCHEMA public TO evalastra_app;
    GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO evalastra_app;
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO evalastra_app;
    GRANT EXECUTE ON FUNCTION app_can_access_team(uuid) TO evalastra_app;
    GRANT EXECUTE ON FUNCTION app_is_org_admin(uuid) TO evalastra_app;
  END IF;
END
$$;
"""
    )
    return "\n".join(statements)
