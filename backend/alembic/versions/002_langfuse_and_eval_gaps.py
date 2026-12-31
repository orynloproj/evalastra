"""Agent Langfuse pull, trajectories, online eval, experiments, eval plans."""

from alembic import op

from app.core.rls import policy_sql, split_sql

revision = "002_langfuse_and_eval_gaps"
down_revision = "001_initial"
branch_labels = None
depends_on = None

STATEMENTS = [
    """
ALTER TABLE agent_versions
  ADD COLUMN IF NOT EXISTS langfuse_host text NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS langfuse_public_key text NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS langfuse_secret_ciphertext text,
  ADD COLUMN IF NOT EXISTS langfuse_project_name varchar(200) NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS langfuse_enabled boolean NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS langfuse_trace_id_path varchar(200),
  ADD COLUMN IF NOT EXISTS online_eval_enabled boolean NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS online_sample_rate double precision NOT NULL DEFAULT 0.1,
  ADD COLUMN IF NOT EXISTS online_poll_interval_seconds integer NOT NULL DEFAULT 60,
  ADD COLUMN IF NOT EXISTS online_lookback_minutes integer NOT NULL DEFAULT 30,
  ADD COLUMN IF NOT EXISTS online_evaluator_keys jsonb NOT NULL DEFAULT '[]'::jsonb,
  ADD COLUMN IF NOT EXISTS online_max_traces_per_poll integer NOT NULL DEFAULT 50
""",
    """
ALTER TABLE evaluation_runs
  ADD COLUMN IF NOT EXISTS run_manifest jsonb NOT NULL DEFAULT '{}'::jsonb,
  ADD COLUMN IF NOT EXISTS scoring_plan jsonb NOT NULL DEFAULT '{}'::jsonb,
  ADD COLUMN IF NOT EXISTS execution_mode varchar(20) NOT NULL DEFAULT 'live',
  ADD COLUMN IF NOT EXISTS experiment_id uuid
""",
    """
ALTER TABLE case_executions
  ADD COLUMN IF NOT EXISTS external_trace_id varchar(200),
  ADD COLUMN IF NOT EXISTS langfuse_pull_status varchar(30) NOT NULL DEFAULT 'none',
  ADD COLUMN IF NOT EXISTS external_trace jsonb,
  ADD COLUMN IF NOT EXISTS trajectory jsonb
""",
    """
CREATE TABLE IF NOT EXISTS experiments (
  id uuid PRIMARY KEY,
  team_id uuid NOT NULL REFERENCES teams(id),
  name varchar(200) NOT NULL,
  description text NOT NULL DEFAULT '',
  primary_metrics jsonb NOT NULL DEFAULT '[]'::jsonb,
  baseline_agent_version_id uuid,
  candidate_agent_version_id uuid,
  status varchar(30) NOT NULL DEFAULT 'active',
  created_by uuid REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_experiments_id_team UNIQUE (id, team_id)
)
""",
    "CREATE INDEX IF NOT EXISTS ix_experiments_team_created ON experiments (team_id, created_at)",
    """
CREATE TABLE IF NOT EXISTS online_eval_cursors (
  id uuid PRIMARY KEY,
  team_id uuid NOT NULL REFERENCES teams(id),
  agent_version_id uuid NOT NULL,
  last_fetched_at timestamptz,
  last_trace_id varchar(200),
  last_error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_online_cursor_agent_version UNIQUE (agent_version_id)
)
""",
    """
CREATE TABLE IF NOT EXISTS online_trace_evaluations (
  id uuid PRIMARY KEY,
  team_id uuid NOT NULL REFERENCES teams(id),
  agent_version_id uuid NOT NULL,
  external_trace_id varchar(200) NOT NULL,
  session_id varchar(200),
  status varchar(30) NOT NULL DEFAULT 'scored',
  trajectory jsonb NOT NULL DEFAULT '{}'::jsonb,
  scores jsonb NOT NULL DEFAULT '[]'::jsonb,
  safety_failed boolean NOT NULL DEFAULT false,
  experiment_id varchar(200),
  variant varchar(100),
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_online_trace_eval_id_team UNIQUE (id, team_id),
  CONSTRAINT uq_online_trace_external UNIQUE (team_id, external_trace_id)
)
""",
    "CREATE INDEX IF NOT EXISTS ix_online_trace_team_created ON online_trace_evaluations (team_id, created_at)",
    """
CREATE TABLE IF NOT EXISTS feedback_events (
  id uuid PRIMARY KEY,
  team_id uuid NOT NULL REFERENCES teams(id),
  target_type varchar(40) NOT NULL,
  target_id uuid NOT NULL,
  author_id uuid REFERENCES users(id),
  rating integer,
  label varchar(80) NOT NULL DEFAULT '',
  comment text NOT NULL DEFAULT '',
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
)
""",
    "CREATE INDEX IF NOT EXISTS ix_feedback_team_created ON feedback_events (team_id, created_at)",
    """
CREATE TABLE IF NOT EXISTS dataset_slices (
  id uuid PRIMARY KEY,
  team_id uuid NOT NULL REFERENCES teams(id),
  dataset_version_id uuid NOT NULL,
  name varchar(120) NOT NULL,
  tag_filter jsonb NOT NULL DEFAULT '[]'::jsonb,
  is_golden boolean NOT NULL DEFAULT false,
  description text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_dataset_slice_name UNIQUE (dataset_version_id, name)
)
""",
    "CREATE INDEX IF NOT EXISTS ix_dataset_slices_team ON dataset_slices (team_id, created_at)",
    """
CREATE TABLE IF NOT EXISTS eval_plans (
  id uuid PRIMARY KEY,
  team_id uuid NOT NULL REFERENCES teams(id),
  name varchar(200) NOT NULL,
  version integer NOT NULL DEFAULT 1,
  dataset_version_id uuid,
  slice_id uuid,
  agent_version_id uuid,
  evaluator_keys jsonb NOT NULL DEFAULT '[]'::jsonb,
  scoring_plan jsonb NOT NULL DEFAULT '{}'::jsonb,
  thresholds jsonb NOT NULL DEFAULT '{}'::jsonb,
  online_sampling jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_by uuid REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT uq_eval_plans_id_team UNIQUE (id, team_id),
  CONSTRAINT uq_eval_plan_version UNIQUE (team_id, name, version)
)
""",
    "CREATE INDEX IF NOT EXISTS ix_eval_plans_team ON eval_plans (team_id, created_at)",
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement.strip())
    for statement in split_sql(policy_sql()):
        op.execute(statement)


def downgrade() -> None:
    for statement in [
        "DROP TABLE IF EXISTS eval_plans",
        "DROP TABLE IF EXISTS dataset_slices",
        "DROP TABLE IF EXISTS feedback_events",
        "DROP TABLE IF EXISTS online_trace_evaluations",
        "DROP TABLE IF EXISTS online_eval_cursors",
        "DROP TABLE IF EXISTS experiments",
        """
ALTER TABLE case_executions
  DROP COLUMN IF EXISTS trajectory,
  DROP COLUMN IF EXISTS external_trace,
  DROP COLUMN IF EXISTS langfuse_pull_status,
  DROP COLUMN IF EXISTS external_trace_id
""",
        """
ALTER TABLE evaluation_runs
  DROP COLUMN IF EXISTS experiment_id,
  DROP COLUMN IF EXISTS execution_mode,
  DROP COLUMN IF EXISTS scoring_plan,
  DROP COLUMN IF EXISTS run_manifest
""",
        """
ALTER TABLE agent_versions
  DROP COLUMN IF EXISTS online_max_traces_per_poll,
  DROP COLUMN IF EXISTS online_evaluator_keys,
  DROP COLUMN IF EXISTS online_lookback_minutes,
  DROP COLUMN IF EXISTS online_poll_interval_seconds,
  DROP COLUMN IF EXISTS online_sample_rate,
  DROP COLUMN IF EXISTS online_eval_enabled,
  DROP COLUMN IF EXISTS langfuse_trace_id_path,
  DROP COLUMN IF EXISTS langfuse_enabled,
  DROP COLUMN IF EXISTS langfuse_project_name,
  DROP COLUMN IF EXISTS langfuse_secret_ciphertext,
  DROP COLUMN IF EXISTS langfuse_public_key,
  DROP COLUMN IF EXISTS langfuse_host
""",
    ]:
        op.execute(statement.strip())
