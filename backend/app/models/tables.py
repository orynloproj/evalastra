from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, uuid_pk

def _team_fk() -> ForeignKey:
    return ForeignKey("teams.id")


class Organization(Base, TimestampMixin):
    __tablename__ = "organizations"

    id: Mapped[UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    settings: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class Team(Base, TimestampMixin):
    __tablename__ = "teams"
    __table_args__ = (UniqueConstraint("organization_id", "slug", name="uq_team_org_slug"),)

    id: Mapped[UUID] = uuid_pk()
    organization_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False)
    settings: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class OrganizationMembership(Base, TimestampMixin):
    __tablename__ = "organization_memberships"
    __table_args__ = (UniqueConstraint("organization_id", "user_id", name="uq_org_user"),)

    id: Mapped[UUID] = uuid_pk()
    organization_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    user_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    role: Mapped[str] = mapped_column(String(50), nullable=False)


class TeamMembership(Base, TimestampMixin):
    __tablename__ = "team_memberships"
    __table_args__ = (
        UniqueConstraint("team_id", "user_id", name="uq_team_user"),
        CheckConstraint(
            "role in ('team_admin','agent_owner','developer','reviewer','viewer')",
            name="ck_team_role",
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    user_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    role: Mapped[str] = mapped_column(String(50), nullable=False)


class Invitation(Base, TimestampMixin):
    __tablename__ = "invitations"

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    role: Mapped[str] = mapped_column(String(50), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    invited_by: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'pending'"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RefreshToken(Base, TimestampMixin):
    __tablename__ = "refresh_tokens"

    id: Mapped[UUID] = uuid_pk()
    user_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))


class Agent(Base, TimestampMixin):
    __tablename__ = "agents"
    __table_args__ = (
        UniqueConstraint("id", "team_id", name="uq_agents_id_team"),
        Index("ix_agents_team_created", "team_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    created_by: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class AgentVersion(Base, TimestampMixin):
    __tablename__ = "agent_versions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["agent_id", "team_id"],
            ["agents.id", "agents.team_id"],
            name="fk_agent_versions_agent",
        ),
        UniqueConstraint("id", "team_id", name="uq_agent_versions_id_team"),
        UniqueConstraint("agent_id", "version", name="uq_agent_version_label"),
        Index("ix_agent_versions_team_created", "team_id", "created_at"),
        CheckConstraint("http_method in ('GET','POST','PUT')", name="ck_http_method"),
        CheckConstraint("auth_type in ('none','bearer','api_key','basic')", name="ck_auth_type"),
        CheckConstraint(
            "session_strategy in ('none','server_managed','client_managed','history_managed')",
            name="ck_session_strategy",
        ),
        CheckConstraint("status in ('draft','active','archived')", name="ck_agent_version_status"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    agent_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'draft'"))
    endpoint_url: Mapped[str] = mapped_column(Text, nullable=False)
    http_method: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'POST'"))
    auth_type: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'none'"))
    secret_ciphertext: Mapped[str | None] = mapped_column(Text)
    secret_header_name: Mapped[str | None] = mapped_column(String(100))
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("30"))
    max_concurrency: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("2"))
    request_mapping: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    response_mapping: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    supports_single_turn: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    supports_multi_turn: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    supports_hitl: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    session_strategy: Mapped[str] = mapped_column(String(40), nullable=False, server_default=text("'none'"))
    resume_endpoint_url: Mapped[str | None] = mapped_column(Text)
    resume_mapping: Mapped[dict | None] = mapped_column(JSONB)
    # Agent Langfuse = pull source for trajectories (not team export).
    langfuse_host: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    langfuse_public_key: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    langfuse_secret_ciphertext: Mapped[str | None] = mapped_column(Text)
    langfuse_project_name: Mapped[str] = mapped_column(String(200), nullable=False, server_default=text("''"))
    langfuse_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    langfuse_trace_id_path: Mapped[str | None] = mapped_column(String(200))
    online_eval_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    online_sample_rate: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0.1"))
    online_poll_interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("60"))
    online_lookback_minutes: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("30"))
    online_evaluator_keys: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    online_max_traces_per_poll: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("50"))
    created_by: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_validation: Mapped[dict | None] = mapped_column(JSONB)


class Dataset(Base, TimestampMixin):
    __tablename__ = "datasets"
    __table_args__ = (
        UniqueConstraint("id", "team_id", name="uq_datasets_id_team"),
        Index("ix_datasets_team_created", "team_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    created_by: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id"))
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class DatasetVersion(Base, TimestampMixin):
    __tablename__ = "dataset_versions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_id", "team_id"],
            ["datasets.id", "datasets.team_id"],
            name="fk_dataset_versions_dataset",
        ),
        UniqueConstraint("id", "team_id", name="uq_dataset_versions_id_team"),
        UniqueConstraint("dataset_id", "version", name="uq_dataset_version_label"),
        CheckConstraint("status in ('draft','published')", name="ck_dataset_version_status"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    dataset_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'draft'"))
    notes: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TestCase(Base, TimestampMixin):
    __tablename__ = "test_cases"
    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_version_id", "team_id"],
            ["dataset_versions.id", "dataset_versions.team_id"],
            name="fk_test_cases_version",
        ),
        UniqueConstraint("id", "team_id", name="uq_test_cases_id_team"),
        Index("ix_test_cases_version", "dataset_version_id", "order_index"),
        CheckConstraint("case_type in ('single_turn','multi_turn','hitl')", name="ck_case_type"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    dataset_version_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    case_type: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    input_text: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    expected_output: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    tags: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    evaluator_config: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    hitl_spec: Mapped[dict | None] = mapped_column(JSONB)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class TestTurn(Base, TimestampMixin):
    __tablename__ = "test_turns"
    __table_args__ = (
        ForeignKeyConstraint(
            ["test_case_id", "team_id"],
            ["test_cases.id", "test_cases.team_id"],
            name="fk_test_turns_case",
        ),
        UniqueConstraint("test_case_id", "turn_index", name="uq_turn_index"),
        Index("ix_test_turns_case", "test_case_id", "turn_index"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    test_case_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    turn_key: Mapped[str] = mapped_column(String(80), nullable=False)
    user_message: Mapped[str] = mapped_column(Text, nullable=False)
    expected_response: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    evaluator_config: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))


class TestSuite(Base, TimestampMixin):
    __tablename__ = "test_suites"
    __table_args__ = (
        UniqueConstraint("id", "team_id", name="uq_suites_id_team"),
        Index("ix_suites_team_created", "team_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    created_by: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id"))
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class SuiteVersion(Base, TimestampMixin):
    __tablename__ = "suite_versions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["suite_id", "team_id"],
            ["test_suites.id", "test_suites.team_id"],
            name="fk_suite_versions_suite",
        ),
        UniqueConstraint("id", "team_id", name="uq_suite_versions_id_team"),
        CheckConstraint("status in ('draft','published')", name="ck_suite_version_status"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    suite_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'draft'"))


class SuiteDatasetLink(Base, TimestampMixin):
    __tablename__ = "suite_dataset_links"
    __table_args__ = (
        ForeignKeyConstraint(
            ["suite_version_id", "team_id"],
            ["suite_versions.id", "suite_versions.team_id"],
            name="fk_suite_link_suite",
        ),
        ForeignKeyConstraint(
            ["dataset_version_id", "team_id"],
            ["dataset_versions.id", "dataset_versions.team_id"],
            name="fk_suite_link_dataset",
        ),
        UniqueConstraint("suite_version_id", "dataset_version_id", name="uq_suite_dataset"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    suite_version_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    dataset_version_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)


class Evaluator(Base, TimestampMixin):
    __tablename__ = "evaluators"
    __table_args__ = (
        UniqueConstraint("id", "team_id", name="uq_evaluators_id_team"),
        UniqueConstraint("team_id", "key", name="uq_evaluator_key"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    input_schema: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    config_schema: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    is_builtin: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class EvaluatorVersion(Base, TimestampMixin):
    __tablename__ = "evaluator_versions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["evaluator_id", "team_id"],
            ["evaluators.id", "evaluators.team_id"],
            name="fk_evaluator_versions_eval",
        ),
        UniqueConstraint("evaluator_id", "version", name="uq_evaluator_version"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    evaluator_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    definition: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'active'"))


class TeamEvaluatorConfig(Base, TimestampMixin):
    __tablename__ = "team_evaluator_configs"
    __table_args__ = (UniqueConstraint("team_id", "evaluator_key", name="uq_team_evaluator_config"),)

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    evaluator_key: Mapped[str] = mapped_column(String(80), nullable=False)
    config: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))


class EvaluationRun(Base, TimestampMixin):
    __tablename__ = "evaluation_runs"
    __table_args__ = (
        UniqueConstraint("id", "team_id", name="uq_runs_id_team"),
        ForeignKeyConstraint(
            ["agent_version_id", "team_id"],
            ["agent_versions.id", "agent_versions.team_id"],
            name="fk_runs_agent_version",
        ),
        ForeignKeyConstraint(
            ["dataset_version_id", "team_id"],
            ["dataset_versions.id", "dataset_versions.team_id"],
            name="fk_runs_dataset_version",
        ),
        Index("ix_runs_team_status", "team_id", "status"),
        Index("ix_runs_team_created", "team_id", "created_at"),
        Index(
            "uq_run_idempotency",
            "team_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        CheckConstraint(
            "status in ('pending','running','waiting_for_human','completed','failed','cancelled')",
            name="ck_run_status",
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    agent_version_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    dataset_version_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'pending'"))
    concurrency: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("2"))
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("30"))
    repetitions: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    evaluator_keys: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    thresholds: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    idempotency_key: Mapped[str | None] = mapped_column(String(200))
    workflow_id: Mapped[str | None] = mapped_column(String(300))
    experiment_name: Mapped[str | None] = mapped_column(String(200))
    baseline_run_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id"))
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    langfuse_sync_status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'local'"))
    run_manifest: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    scoring_plan: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    execution_mode: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'live'"))
    experiment_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))


class CaseExecution(Base, TimestampMixin):
    __tablename__ = "case_executions"
    __table_args__ = (
        UniqueConstraint("id", "team_id", name="uq_case_exec_id_team"),
        ForeignKeyConstraint(
            ["evaluation_run_id", "team_id"],
            ["evaluation_runs.id", "evaluation_runs.team_id"],
            name="fk_case_exec_run",
        ),
        ForeignKeyConstraint(
            ["test_case_id", "team_id"],
            ["test_cases.id", "test_cases.team_id"],
            name="fk_case_exec_case",
        ),
        Index("ix_case_exec_run", "evaluation_run_id", "team_id"),
        CheckConstraint(
            "status in ('pending','running','passed','failed','error','cancelled','waiting_for_human','unscored')",
            name="ck_case_exec_status",
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    evaluation_run_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    test_case_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    repetition_index: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'pending'"))
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    session_id: Mapped[str | None] = mapped_column(String(200))
    workflow_id: Mapped[str | None] = mapped_column(String(300))
    unauthorized_action: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    external_trace_id: Mapped[str | None] = mapped_column(String(200))
    langfuse_pull_status: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default=text("'none'")
    )
    external_trace: Mapped[dict | None] = mapped_column(JSONB)
    trajectory: Mapped[dict | None] = mapped_column(JSONB)


class TurnExecution(Base, TimestampMixin):
    __tablename__ = "turn_executions"
    __table_args__ = (
        UniqueConstraint("id", "team_id", name="uq_turn_exec_id_team"),
        ForeignKeyConstraint(
            ["case_execution_id", "team_id"],
            ["case_executions.id", "case_executions.team_id"],
            name="fk_turn_exec_case",
        ),
        Index("ix_turn_exec_case", "case_execution_id", "turn_index"),
        CheckConstraint(
            "status in ('pending','passed','failed','error','not_executed','waiting_for_human','unscored')",
            name="ck_turn_exec_status",
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    case_execution_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'pending'"))
    request_payload: Mapped[dict | None] = mapped_column(JSONB)
    response_payload: Mapped[dict | None] = mapped_column(JSONB)
    normalized_response: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvaluationResult(Base, TimestampMixin):
    __tablename__ = "evaluation_results"
    __table_args__ = (
        ForeignKeyConstraint(
            ["case_execution_id", "team_id"],
            ["case_executions.id", "case_executions.team_id"],
            name="fk_results_case",
        ),
        Index("ix_results_case", "case_execution_id"),
        CheckConstraint("status in ('passed','failed','error','unscored')", name="ck_result_status"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    case_execution_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    turn_execution_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    evaluator_key: Mapped[str] = mapped_column(String(80), nullable=False)
    evaluator_version: Mapped[str] = mapped_column(String(40), nullable=False)
    score: Mapped[float | None] = mapped_column()
    passed: Mapped[bool | None] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    evidence: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    judge_model: Mapped[str | None] = mapped_column(String(120))
    rubric_version: Mapped[str | None] = mapped_column(String(40))
    critical: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class HITLInteraction(Base, TimestampMixin):
    __tablename__ = "hitl_interactions"
    __table_args__ = (
        UniqueConstraint("id", "team_id", name="uq_hitl_id_team"),
        ForeignKeyConstraint(
            ["case_execution_id", "team_id"],
            ["case_executions.id", "case_executions.team_id"],
            name="fk_hitl_case",
        ),
        Index("ix_hitl_team_status", "team_id", "status"),
        CheckConstraint(
            "status in ('pending','decided','resumed','timed_out','cancelled')",
            name="ck_hitl_status",
        ),
        CheckConstraint("mode in ('automated','manual')", name="ck_hitl_mode"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    case_execution_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    turn_execution_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    evaluation_run_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    agent_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'pending'"))
    mode: Mapped[str] = mapped_column(String(20), nullable=False)
    pending_action: Mapped[str] = mapped_column(String(200), nullable=False, server_default=text("''"))
    approval_details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    checkpoint_id: Mapped[str | None] = mapped_column(String(200))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    workflow_id: Mapped[str | None] = mapped_column(String(300))


class HITLDecision(Base, TimestampMixin):
    __tablename__ = "hitl_decisions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["interaction_id", "team_id"],
            ["hitl_interactions.id", "hitl_interactions.team_id"],
            name="fk_hitl_decision_interaction",
        ),
        UniqueConstraint("interaction_id", name="uq_hitl_decision_once"),
        CheckConstraint(
            "decision in ('approve','reject','modify','timeout','invalid')",
            name="ck_hitl_decision",
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    interaction_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    reviewer_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id"))
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    modified_payload: Mapped[dict | None] = mapped_column(JSONB)
    comment: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))


class Report(Base, TimestampMixin):
    __tablename__ = "reports"
    __table_args__ = (
        ForeignKeyConstraint(
            ["evaluation_run_id", "team_id"],
            ["evaluation_runs.id", "evaluation_runs.team_id"],
            name="fk_reports_run",
        ),
        UniqueConstraint("evaluation_run_id", name="uq_report_run"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    evaluation_run_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    release_gate: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))


class Annotation(Base, TimestampMixin):
    __tablename__ = "annotations"
    __table_args__ = (Index("ix_annotations_team_created", "team_id", "created_at"),)

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    target_type: Mapped[str] = mapped_column(String(40), nullable=False)
    target_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    author_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    score: Mapped[float | None] = mapped_column()
    label: Mapped[str] = mapped_column(String(80), nullable=False, server_default=text("''"))
    comment: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    sync_status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'local'"))


class LangfuseTeamConfig(Base, TimestampMixin):
    __tablename__ = "langfuse_team_configs"
    __table_args__ = (UniqueConstraint("team_id", name="uq_langfuse_team"),)

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    host: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    public_key: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    secret_ciphertext: Mapped[str | None] = mapped_column(Text)
    project_name: Mapped[str] = mapped_column(String(200), nullable=False, server_default=text("''"))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)


class AuditEvent(Base, TimestampMixin):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_team_created", "team_id", "created_at"),)

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    actor_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(80))
    metadata_json: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


class OutboxEvent(Base, TimestampMixin):
    __tablename__ = "outbox_events"
    __table_args__ = (Index("ix_outbox_status", "status", "next_attempt_at"),)

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)


class Experiment(Base, TimestampMixin):
    __tablename__ = "experiments"
    __table_args__ = (
        UniqueConstraint("id", "team_id", name="uq_experiments_id_team"),
        Index("ix_experiments_team_created", "team_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    primary_metrics: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    baseline_agent_version_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    candidate_agent_version_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'active'"))
    created_by: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id"))


class OnlineEvalCursor(Base, TimestampMixin):
    __tablename__ = "online_eval_cursors"
    __table_args__ = (UniqueConstraint("agent_version_id", name="uq_online_cursor_agent_version"),)

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    agent_version_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_trace_id: Mapped[str | None] = mapped_column(String(200))
    last_error: Mapped[str | None] = mapped_column(Text)


class OnlineTraceEvaluation(Base, TimestampMixin):
    __tablename__ = "online_trace_evaluations"
    __table_args__ = (
        UniqueConstraint("id", "team_id", name="uq_online_trace_eval_id_team"),
        Index("ix_online_trace_team_created", "team_id", "created_at"),
        UniqueConstraint("team_id", "external_trace_id", name="uq_online_trace_external"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    agent_version_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    external_trace_id: Mapped[str] = mapped_column(String(200), nullable=False)
    session_id: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'scored'"))
    trajectory: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    scores: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    safety_failed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    experiment_id: Mapped[str | None] = mapped_column(String(200))
    variant: Mapped[str | None] = mapped_column(String(100))
    metadata_json: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


class FeedbackEvent(Base, TimestampMixin):
    __tablename__ = "feedback_events"
    __table_args__ = (Index("ix_feedback_team_created", "team_id", "created_at"),)

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    target_type: Mapped[str] = mapped_column(String(40), nullable=False)
    target_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    author_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id"))
    rating: Mapped[int | None] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(80), nullable=False, server_default=text("''"))
    comment: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    metadata_json: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


class DatasetSlice(Base, TimestampMixin):
    __tablename__ = "dataset_slices"
    __table_args__ = (
        UniqueConstraint("dataset_version_id", "name", name="uq_dataset_slice_name"),
        Index("ix_dataset_slices_team", "team_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    dataset_version_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    tag_filter: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    is_golden: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))


class EvalPlan(Base, TimestampMixin):
    __tablename__ = "eval_plans"
    __table_args__ = (
        UniqueConstraint("id", "team_id", name="uq_eval_plans_id_team"),
        UniqueConstraint("team_id", "name", "version", name="uq_eval_plan_version"),
        Index("ix_eval_plans_team", "team_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    team_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), _team_fk(), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    dataset_version_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    slice_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    agent_version_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True))
    evaluator_keys: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    scoring_plan: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    thresholds: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    online_sampling: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    created_by: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id"))
