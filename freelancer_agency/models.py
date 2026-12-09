"""Core data models for the Freelancer Agency."""
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, List, Dict, Any
from datetime import datetime, timedelta
import uuid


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
    skills: List[str]
    services: List[str]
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

    @classmethod
    def from_text(cls, text: str, job_id: Optional[str] = None) -> "JobBrief":
        """Parse a job brief from raw text."""
        lines = text.strip().split('\n')
        title = lines[0] if lines else "Untitled Job"
        description = "\n".join(lines[1:]) if len(lines) > 1 else ""
        
        # Try to extract budget and deadline
        budget = 0.0
        deadline_days = 7
        import re
        budget_match = re.search(r'\$(\d+(?:,\d{3})*(?:\.\d+)?)', text)
        if budget_match:
            budget = float(budget_match.group(1).replace(",", ""))
        deadline_match = re.search(r'(\d+)\s*days?', text, re.IGNORECASE)
        if deadline_match:
            deadline_days = int(deadline_match.group(1))
        
        return cls(
            id=job_id or str(uuid.uuid4())[:8],
            title=title,
            description=description,
            budget=budget,
            deadline_days=deadline_days,
            raw_text=text
        )


@dataclass
class JobScore:
    job_id: str
    fit: int  # 1-10
    pay: int  # 1-10
    risk: int  # 1-10
    est_hours: float
    effective_rate: float
    flags: List[str] = field(default_factory=list)
    is_scam_risk: bool = False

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
    clarifying_questions: List[str]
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
    files: Dict[str, str] = field(default_factory=dict)
    hours_spent: float = 0.0
    notes: str = ""


@dataclass
class QAResult:
    job_id: str
    passed: bool
    notes: List[str] = field(default_factory=list)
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
    tasks: List[Task] = field(default_factory=list)
    delivery: Optional[Delivery] = None
    qa_result: Optional[QAResult] = None
    finance: Optional[FinanceEntry] = None
    client_messages: List[ClientMessage] = field(default_factory=list)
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
    what_worked: List[str]
    what_failed: List[str]
    changes_next_week: List[str]
    proposals_to_send: int
    monthly_projection: float