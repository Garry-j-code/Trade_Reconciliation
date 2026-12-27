"""Pydantic request/response models for the recon API."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.agent.enums import RootCause, SuggestedAction


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    db: Literal["connected", "unavailable"]
    # Lets the console detect a site published without Cognito config: if the
    # API enforces auth but config.json says otherwise, the app must not boot.
    auth: Literal["required", "disabled"] = "disabled"


class BreaksByType(BaseModel):
    break_type: str
    count: int
    members: list[str] = Field(default_factory=list)


class SummaryResponse(BaseModel):
    """Pair-based dashboard metrics (not normalized-leg or match-row counts)."""

    total_trades: int
    pair_count: int = 0
    broker_leg_count: int = 0
    desk_leg_count: int = 0
    match_count: int
    matched_pair_count: int = 0
    match_row_count: int = 0
    break_count: int
    open_break_count: int
    pct_clean_matched: float
    breaks_by_type: list[BreaksByType]
    notional_at_risk: float
    break_type_options: list[str] = Field(default_factory=list)
    others_break_types: list[str] = Field(default_factory=list)


class BreakListItem(BaseModel):
    break_id: UUID
    break_type: str
    display_type: str | None = None
    status: str
    symbol: str | None = None
    trade_date: date | None = None
    executed_at: datetime | None = None
    pair_id: str | None = None
    desk: str | None = None
    notional_at_risk: float = 0.0
    created_at: datetime | None = None
    last_action: str | None = None
    last_actor: str | None = None
    last_decided_at: datetime | None = None
    last_note: str | None = None


class PaginatedBreaks(BaseModel):
    items: list[BreakListItem]
    total: int
    page: int
    page_size: int
    break_type_options: list[str] = Field(default_factory=list)
    others_break_types: list[str] = Field(default_factory=list)


class NormalizedTradeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    trade_id: str
    source: str
    symbol: str
    trade_date: date
    executed_at: datetime | None = None
    settlement_date: date
    settlement_datetime: datetime | None = None
    side: str
    quantity: float
    price: float
    currency: str
    account: str
    executing_party: str
    pair_id: str | None = None
    raw_payload: dict[str, Any] | None = None


class SideBySide(BaseModel):
    trade_ids: list[str]
    normalized: list[NormalizedTradeOut]
    raw: list[dict[str, Any]]


class EvidenceOut(BaseModel):
    tool: str
    result_summary: str


class SuggestionOut(BaseModel):
    """§6.3 agent contract. Null fields when no suggestion row exists yet."""

    break_id: UUID
    root_cause: str | None = None
    confidence: float | None = None
    explanation: str | None = None
    suggested_action: str | None = None
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    suggestion_id: UUID | None = None
    inferred: bool = False
    tool_calls: int = 0
    review_route: str = "manual_review"


class AuditDecisionOut(BaseModel):
    audit_id: UUID
    actor: str
    action: str
    override_note: str | None = None
    created_at: datetime | None = None
    suggestion_id: UUID | None = None
    root_cause: str | None = None
    suggested_action: str | None = None
    explanation: str | None = None


class BreakDetailResponse(BaseModel):
    break_id: UUID
    break_type: str
    status: str
    symbol: str | None = None
    trade_date: date | None = None
    executed_at: datetime | None = None
    pair_id: str | None = None
    desk: str | None = None
    notional_at_risk: float = 0.0
    detail: dict[str, Any] | None = None
    cluster_id: UUID | None = None
    created_at: datetime | None = None
    broker_side: SideBySide
    desk_side: SideBySide
    suggestion: SuggestionOut
    review_routing: Literal["one_click", "manual_review"]
    decisions: list[AuditDecisionOut] = Field(default_factory=list)


class MatchListItem(BaseModel):
    match_id: UUID
    broker_trade_id: str
    desk_trade_id: str
    pair_id: str | None = None
    match_pass: str
    created_at: datetime | None = None


class PaginatedMatches(BaseModel):
    items: list[MatchListItem]
    total: int
    page: int
    page_size: int


class ReconRunRequest(BaseModel):
    input_dir: str | None = None
    replace: bool = False
    mode: str = "rematch"
    trade_date: date | None = None


class ReconRunResponse(BaseModel):
    broker_rows: int
    desk_rows: int
    normalized_rows: int
    match_count: int
    break_count: int
    breaks_by_type: dict[str, int]
    elapsed_seconds: float
    db_loaded: bool
    investigate_status: str | None = None
    investigate_job_id: str | None = None
    investigate_attempted: int | None = None
    investigate_written: int | None = None
    investigate_failed: int | None = None


class InvestigateStatusResponse(BaseModel):
    """In-memory status of the post-rematch Bedrock investigation job."""

    job_id: str | None = None
    status: str
    attempted: int | None = None
    written: int | None = None
    failed: int | None = None


class ApprovalRequest(BaseModel):
    actor: str | None = None
    note: str | None = None


class OverrideRequest(BaseModel):
    actor: str | None = None
    note: str = Field(..., min_length=1)


class ApprovalResponse(BaseModel):
    break_id: UUID
    status: str
    action: str
    audit_id: UUID
    suggestion_id: UUID | None = None


# --- step 6 agent endpoints ---


class ChatTurn(BaseModel):
    """One earlier message in the Investigate chat for this break."""

    role: Literal["analyst", "agent"]
    text: str = Field(default="", max_length=4000)


class InvestigateRequest(BaseModel):
    message: str = Field(
        default="",
        max_length=4000,
        description="Analyst note; empty means investigate with break context only",
    )
    history: list[ChatTurn] = Field(
        default_factory=list,
        max_length=40,
        description=(
            "Earlier chat turns for this break, oldest first, not including "
            "``message``. Sent to the model as the conversation so far."
        ),
    )
    provider: str | None = Field(
        default=None, description="stub | bedrock (default: AGENT_LLM_PROVIDER)"
    )
    tools_enabled: bool = True


class BreakInvestigateAccepted(BaseModel):
    """POST /investigate returns immediately so CloudFront does not 504."""

    job_id: str
    break_id: UUID
    status: str
    message: str = ""


class DecisionRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=128)
    note: str | None = None


class DecisionResponse(BaseModel):
    break_id: UUID
    action: str
    status: str
    audit_id: UUID


class BreakOut(BaseModel):
    break_id: UUID
    break_type: str
    status: str
    symbol: str | None = None
    trade_date: str | None = None
    pair_id: str | None = None
    detail: dict[str, Any] | None = None
    cluster_id: UUID | None = None


class AgentSuggestionOut(BaseModel):
    """Filled agent suggestion (enums required)."""

    break_id: UUID
    root_cause: RootCause
    confidence: float
    explanation: str
    suggested_action: SuggestedAction
    evidence: list[EvidenceOut]
    inferred: bool = False
    tool_calls: int = 0
    review_route: str = "manual_review"
    suggestion_id: UUID | None = None


class BreakInvestigateJobOut(BaseModel):
    job_id: str
    break_id: UUID
    status: str
    message: str = ""
    reply: str | None = None
    error: str | None = None
    suggestion: AgentSuggestionOut | None = None
