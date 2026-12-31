from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)


class RefreshRequest(BaseModel):
    refresh_token: str


class MembershipOut(BaseModel):
    team_id: UUID
    team_name: str
    organization_id: UUID
    organization_name: str
    role: str


class MeOut(BaseModel):
    id: UUID
    email: EmailStr
    full_name: str
    is_platform_admin: bool
    memberships: list[MembershipOut]


class TeamCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    organization_id: UUID
    slug: str | None = None


class TeamOut(BaseModel):
    id: UUID
    organization_id: UUID
    name: str
    slug: str
    settings: dict[str, Any]
    is_demo: bool


class InvitationCreate(BaseModel):
    email: EmailStr
    role: str


class MemberUpdate(BaseModel):
    role: str


class AgentLangfuseIn(BaseModel):
    host: str = ""
    public_key: str = ""
    secret_key: str | None = None
    project_name: str = ""
    enabled: bool = False
    trace_id_path: str | None = None


class AgentOnlineEvalIn(BaseModel):
    enabled: bool = False
    sample_rate: float = Field(default=0.1, ge=0, le=1)
    poll_interval_seconds: int = Field(default=60, ge=10, le=3600)
    lookback_minutes: int = Field(default=30, ge=1, le=1440)
    evaluator_keys: list[str] = Field(default_factory=list)
    max_traces_per_poll: int = Field(default=50, ge=1, le=500)


class AgentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str = ""
    version: str = "1.0.0"
    endpoint_url: str
    http_method: str = "POST"
    auth_type: str = "none"
    secret: str | None = None
    secret_header_name: str | None = None
    timeout_seconds: int = 30
    max_concurrency: int = 2
    request_mapping: dict[str, Any] = Field(default_factory=dict)
    response_mapping: dict[str, Any] = Field(default_factory=dict)
    supports_single_turn: bool = True
    supports_multi_turn: bool = False
    supports_hitl: bool = False
    session_strategy: str = "none"
    resume_endpoint_url: str | None = None
    resume_mapping: dict[str, Any] | None = None
    langfuse: AgentLangfuseIn | None = None
    online_eval: AgentOnlineEvalIn | None = None


class AgentVersionCreate(AgentCreate):
    pass


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = None


class ValidateRequest(BaseModel):
    confirm: bool = False
    sample_input: str = "capital of france"


class DatasetCreate(BaseModel):
    name: str
    description: str = ""


class SuiteCreate(BaseModel):
    name: str
    description: str = ""


class SuiteUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = None


class CaseIn(BaseModel):
    name: str
    case_type: str
    input_text: str = ""
    expected_output: str = ""
    tags: list[str] = Field(default_factory=list)
    evaluator_config: dict[str, Any] = Field(default_factory=dict)
    hitl_spec: dict[str, Any] | None = None
    turns: list[dict[str, Any]] = Field(default_factory=list)


class ImportRequest(BaseModel):
    format: str
    content: str
    dry_run: bool = False


class EvaluationCreate(BaseModel):
    name: str
    agent_version_id: UUID
    dataset_version_id: UUID
    evaluator_keys: list[str]
    concurrency: int = 2
    timeout_seconds: int = 30
    repetitions: int = 1
    experiment_name: str | None = None
    baseline_run_id: UUID | None = None
    thresholds: dict[str, Any] = Field(default_factory=dict)
    scoring_plan: dict[str, Any] = Field(default_factory=dict)
    execution_mode: str = "live"
    slice_id: UUID | None = None
    eval_plan_id: UUID | None = None
    replay_trajectory: dict[str, Any] | None = None
    seed: int | None = None


class FeedbackIn(BaseModel):
    target_type: str
    target_id: UUID
    rating: int | None = Field(default=None, ge=-1, le=1)
    label: str = ""
    comment: str = ""


class ExperimentCreate(BaseModel):
    name: str
    description: str = ""
    primary_metrics: list[str] = Field(default_factory=lambda: ["overall_success_rate"])
    baseline_agent_version_id: UUID | None = None
    candidate_agent_version_id: UUID | None = None


class EvalPlanCreate(BaseModel):
    name: str
    dataset_version_id: UUID | None = None
    slice_id: UUID | None = None
    agent_version_id: UUID | None = None
    evaluator_keys: list[str] = Field(default_factory=list)
    scoring_plan: dict[str, Any] = Field(default_factory=dict)
    thresholds: dict[str, Any] = Field(default_factory=dict)
    online_sampling: dict[str, Any] = Field(default_factory=dict)


class DatasetSliceCreate(BaseModel):
    name: str
    tag_filter: list[str] = Field(default_factory=list)
    is_golden: bool = False
    description: str = ""


class PromoteTraceIn(BaseModel):
    dataset_version_id: UUID
    name: str | None = None


class DecisionIn(BaseModel):
    decision: str
    modified_payload: dict[str, Any] | None = None
    comment: str = ""


class AnnotationIn(BaseModel):
    target_type: str
    target_id: UUID
    score: float | None = None
    label: str = ""
    comment: str = ""


class EvaluatorConfigIn(BaseModel):
    config: dict[str, Any]


class LangfuseConfigIn(BaseModel):
    host: str = ""
    public_key: str = ""
    secret_key: str | None = None
    project_name: str = ""
    enabled: bool = False


class JudgeConfigIn(BaseModel):
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None


class OrgUpdate(BaseModel):
    name: str | None = None
    settings: dict[str, Any] | None = None


class TeamSettingsUpdate(BaseModel):
    settings: dict[str, Any]


class Page(BaseModel):
    items: list[Any]
    total: int
    limit: int
    offset: int


class HealthOut(BaseModel):
    status: str
    time: datetime
