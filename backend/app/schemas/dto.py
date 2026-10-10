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


class AgentVersionCreate(AgentCreate):
    pass


class ValidateRequest(BaseModel):
    confirm: bool = False
    sample_input: str = "capital of france"


class DatasetCreate(BaseModel):
    name: str
    description: str = ""


class SuiteCreate(BaseModel):
    name: str
    description: str = ""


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
