"""Core data models for the Freelancer Agency."""

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional

# A money amount may be written with a leading symbol/code or a trailing code.
# Bare numbers are deliberately NOT parsed: "5,000 rows" must never become a budget.
_CURRENCY_BEFORE = r"(?:USD|INR|EUR|GBP|Rs\.?|₹|\$|€|£)"
_CURRENCY_AFTER = r"(?:USD|INR|EUR|GBP)"
_AMOUNT = r"\d[\d,]*(?:\.\d+)?"
_BUDGET_RE = re.compile(
    rf"{_CURRENCY_BEFORE}\s?(?P<before>{_AMOUNT})|(?P<after>{_AMOUNT})\s?{_CURRENCY_AFTER}",
    re.IGNORECASE,
)
_DEADLINE_RE = re.compile(r"(\d+)\s*(day|week|hour)s?\b", re.IGNORECASE)


class JobStatus(Enum):
    SCOUTED = "scouted"
    PROPOSED = "proposed"
    WON = "won"
    IN_PROGRESS = "in_progress"
    DELIVERED = "delivered"
    REVISION_REQUESTED = "revision_requested"
    APPROVED = "approved"
    PAID = "paid"
    LOST = "lost"
    CLOSED = "closed"


class JobRisk(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass
class Profile:
    skills: list[str]
    services: list[str]
    hours_per_week: int
    min_hourly_rate: float
    tone: str = "simple, clear, professional English"


@dataclass
class JobBrief:
    id: str
    title: str
    description: str
    budget: float
    deadline_days: int
    client_message: str = ""
    raw_text: str = ""

    @property
    def dedupe_key(self) -> str:
        """Normalised text used to recognise the same brief submitted twice."""
        return " ".join(self.raw_text.lower().split())

    @classmethod
    def from_text(cls, text: str, job_id: Optional[str] = None) -> "JobBrief":
        """Parse a job brief from raw text."""
        lines = text.strip().split("\n")
        title = lines[0].strip() if lines and lines[0].strip() else "Untitled Job"
        description = "\n".join(lines[1:]) if len(lines) > 1 else ""

        budget = 0.0
        budget_match = _BUDGET_RE.search(text)
        if budget_match:
            raw_amount = budget_match.group("before") or budget_match.group("after")
            budget = float(raw_amount.replace(",", ""))

        deadline_days = 7
        deadline_match = _DEADLINE_RE.search(text)
        if deadline_match:
            value = int(deadline_match.group(1))
            unit = deadline_match.group(2).lower()
            if unit == "hour":
                value = -(-value // 24)  # ceil, so 48 hours -> 2 days
            elif unit == "week":
                value = value * 7
            deadline_days = max(1, value)

        return cls(
            id=job_id or str(uuid.uuid4())[:8],
            title=title,
            description=description,
            budget=budget,
            deadline_days=deadline_days,
            raw_text=text,
        )


@dataclass
class JobScore:
    job_id: str
    fit: int  # 1-10
    pay: int  # 1-10
    risk: int  # 1-10
    est_hours: float
    effective_rate: float
    flags: list[str] = field(default_factory=list)
    is_scam_risk: bool = False
    scam_indicators: list[str] = field(default_factory=list)

    @property
    def avg_score(self) -> float:
        return (self.fit + self.pay + (10 - self.risk)) / 3


@dataclass
class CEODecision:
    job_id: str
    go: bool
    reason: str
    suggested_price: Optional[float] = None


@dataclass
class Proposal:
    job_id: str
    content: str
    clarifying_questions: list[str]
    word_count: int


@dataclass
class Task:
    id: str
    job_id: str
    description: str
    est_hours: float
    deadline: datetime
    status: str = "pending"  # pending, in_progress, done
    actual_hours: float = 0.0


@dataclass
class Delivery:
    job_id: str
    content: str
    files: dict[str, str] = field(default_factory=dict)
    hours_spent: float = 0.0
    notes: str = ""


@dataclass
class QAResult:
    job_id: str
    passed: bool
    notes: list[str] = field(default_factory=list)
    revision_number: int = 0


@dataclass
class FinanceEntry:
    job_id: str
    budget: float
    hours_logged: float
    effective_rate: float
    profit: float
    verdict: str  # WORTH IT, NOT WORTH IT
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class ClientMessage:
    job_id: str
    from_client: bool
    content: str
    timestamp: datetime = field(default_factory=datetime.now)
    scenario: str = ""


@dataclass
class Job:
    brief: JobBrief
    score: Optional[JobScore] = None
    decision: Optional[CEODecision] = None
    proposal: Optional[Proposal] = None
    tasks: list[Task] = field(default_factory=list)
    delivery: Optional[Delivery] = None
    qa_result: Optional[QAResult] = None
    finance: Optional[FinanceEntry] = None
    client_messages: list[ClientMessage] = field(default_factory=list)
    status: JobStatus = JobStatus.SCOUTED
    revision_count: int = 0
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)


@dataclass
class WeeklyReport:
    week_start: datetime
    jobs_completed: int
    total_hours: float
    total_income: float
    avg_effective_rate: float
    what_worked: list[str]
    what_failed: list[str]
    changes_next_week: list[str]
    proposals_to_send: int
    monthly_projection: float
