from enum import Enum
from pydantic import BaseModel, Field


class ToolTier(str, Enum):
    shell = "shell"
    browser = "browser"
    gui = "gui"


class StepStatus(str, Enum):
    pending = "PENDING"
    active = "ACTIVE"
    pass_ = "PASS"
    fail = "FAIL"
    replanned = "REPLANNED"


class PlanStep(BaseModel):
    id: str
    description: str
    verify_criteria: str
    tool_tier: ToolTier
    status: StepStatus = StepStatus.pending


class SensorReport(BaseModel):
    exit_code: int | None = None
    error_pattern: bool = False
    stderr: str = ""
    file_changed: bool = False
    file_changes: list[dict] = Field(default_factory=list)
    screenshot_changed: bool = True
    screenshot_diff_ratio: float = 1.0
    flags: list[str] = Field(default_factory=list)
    # Zoomed click-verification crops (paths inside the container).
    click_crop_before: str | None = None
    click_crop_after: str | None = None


class Verdict(BaseModel):
    verdict: str
    evidence: str


class Event(BaseModel):
    type: str
    role: str
    tag: str
    step: int = 0
    replan_count: int = 0
    message: str = ""
    elapsed_s: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: str = ""
    data: dict = Field(default_factory=dict)


class AgentStatus(str, Enum):
    running = "RUNNING"
    success = "SUCCESS"
    failure = "FAILURE"
    needs_user = "NEEDS_USER"
    stopped = "STOPPED"


class AgentState(BaseModel):
    task: str
    run_id: str = ""
    plan: list[PlanStep] = Field(default_factory=list)
    current_step: int = 0
    replan_count: int = 0
    steps_used: int = 0
    handoffs: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    best_snapshot: str = ""
    lessons_this_run: list[str] = Field(default_factory=list)
    status: AgentStatus = AgentStatus.running
    events: list[Event] = Field(default_factory=list)
