"""Agent implementations for the Freelancer Agency."""

import re
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from typing import Any, Optional

from .models import (
    CEODecision,
    Delivery,
    FinanceEntry,
    Job,
    JobBrief,
    JobScore,
    JobStatus,
    Profile,
    Proposal,
    QAResult,
    Task,
    WeeklyReport,
)

# Brief text is untrusted input. Everything the tool says about it is derived from
# these parsers, never from the raw string, so a hostile brief cannot change what we
# claim to the client.
_ROWS_RE = re.compile(r"(\d[\d,]*)\s*rows?\b", re.IGNORECASE)
_POST_COUNT_RE = re.compile(r"(\d+)\s*(?:blog\s*)?(?:posts?|articles?)\b", re.IGNORECASE)
_WORD_COUNT_RE = re.compile(r"(\d[\d,]*)\s*words?\b", re.IGNORECASE)


def _as_int(match: Optional[re.Match], default: int) -> int:
    if not match:
        return default
    return int(match.group(1).replace(",", ""))


def job_kind(brief: JobBrief) -> str:
    """Classify a brief once, so every agent agrees on what kind of work it is."""
    text = f"{brief.title} {brief.description}".lower()
    if "excel" in text or "spreadsheet" in text or "data clean" in text:
        return "excel"
    if "landing page" in text:
        return "landing"
    if "blog" in text or "article" in text:
        return "blog"
    return "generic"


def requested_rows(brief: JobBrief) -> Optional[int]:
    """How many spreadsheet rows the brief asks for, or None if it never says."""
    match = _ROWS_RE.search(f"{brief.title}\n{brief.description}")
    return int(match.group(1).replace(",", "")) if match else None


def _rows_phrase(rows: Optional[int]) -> str:
    return f" ({rows:,} rows)" if rows else ""


def requested_blog_plan(brief: JobBrief) -> tuple[int, int]:
    """How many posts and how many words per post the brief asks for."""
    text = f"{brief.title}\n{brief.description}"
    post_match = _POST_COUNT_RE.search(text)
    count = _as_int(post_match, 1)
    if count < 1:
        count = 1
    words = _as_int(_WORD_COUNT_RE.search(text), 800)
    return count, max(100, words)


class BaseAgent(ABC):
    def __init__(self, profile: Profile):
        self.profile = profile

    @abstractmethod
    def run(self, *args, **kwargs) -> Any:
        pass


class CEOAgent(BaseAgent):
    """Sets weekly goal and makes final go/no-go decisions."""

    def run(self, jobs: list[Job]) -> dict[str, CEODecision]:
        """Make go/no-go decisions for all scored jobs."""
        decisions = {}
        weekly_goal = self._calculate_weekly_goal()

        for job in jobs:
            if not job.score:
                continue

            decision = self._decide(job, weekly_goal)
            decisions[job.brief.id] = decision
            job.decision = decision
            job.status = JobStatus.PROPOSED if decision.go else JobStatus.CLOSED

        return decisions

    def _calculate_weekly_goal(self) -> dict[str, Any]:
        min_weekly = self.profile.hours_per_week * self.profile.min_hourly_rate
        target_weekly = min_weekly * 1.5  # 50% buffer
        return {
            "min_income": min_weekly,
            "target_income": target_weekly,
            "target_hours": self.profile.hours_per_week,
            "target_jobs": 2,
        }

    def _decide(self, job: Job, weekly_goal: dict) -> CEODecision:
        score = job.score
        brief = job.brief

        # Scam indicators are a hard stop. The score is advisory; this is not.
        if score.is_scam_risk:
            indicators = ", ".join(score.scam_indicators) or "flagged brief"
            return CEODecision(
                job_id=brief.id,
                go=False,
                reason=f"Do not engage: scam indicators in brief ({indicators})",
            )

        # Reject if effective rate below minimum
        if score.effective_rate < self.profile.min_hourly_rate:
            suggested = self.profile.min_hourly_rate * score.est_hours * 1.2
            return CEODecision(
                job_id=brief.id,
                go=False,
                reason=f"Effective rate ${score.effective_rate:.1f}/hr below ${self.profile.min_hourly_rate}/hr floor",
                suggested_price=round(suggested, 2),
            )

        # Reject if effective rate too close to floor (burnout risk) AND high hours
        if (
            score.effective_rate < self.profile.min_hourly_rate * 1.5
            and score.est_hours > self.profile.hours_per_week * 0.5
        ):
            suggested = self.profile.min_hourly_rate * 1.5 * score.est_hours
            return CEODecision(
                job_id=brief.id,
                go=False,
                reason=f"Rate ${score.effective_rate:.1f}/hr too close to floor for {score.est_hours:.0f}hr job (burnout risk)",
                suggested_price=round(suggested, 2),
            )

        # Reject if too risky
        if score.risk >= 8:
            return CEODecision(
                job_id=brief.id, go=False, reason=f"Risk score {score.risk}/10 too high"
            )

        # Accept with reason
        reasons = []
        if score.fit >= 8:
            reasons.append("strong skill fit")
        if score.pay >= 7:
            reasons.append("good pay")
        if score.est_hours <= self.profile.hours_per_week * 0.5:
            reasons.append("fits schedule")
        if score.effective_rate >= self.profile.min_hourly_rate * 2:
            reasons.append("comfortable margin")

        return CEODecision(job_id=brief.id, go=True, reason=f"GO: {', '.join(reasons)}")

    def get_weekly_goal_summary(self) -> str:
        goal = self._calculate_weekly_goal()
        return (
            f"Weekly Goal: {goal['target_jobs']} jobs, "
            f"~{goal['target_hours']} hrs, "
            f"≥${goal['target_income']:.0f} income "
            f"(floor: ${goal['min_income']:.0f})"
        )


class JobScoutAgent(BaseAgent):
    """Scores jobs on fit, pay, risk and estimates effective hourly rate."""

    def run(self, briefs: list[JobBrief]) -> dict[str, JobScore]:
        scores = {}
        for brief in briefs:
            score = self._score_job(brief)
            scores[brief.id] = score
        return scores

    def _score_job(self, brief: JobBrief) -> JobScore:
        text = (brief.title + " " + brief.description).lower()

        # Fit score (1-10)
        fit = self._calculate_fit(text)

        # Pay score (1-10)
        pay = self._calculate_pay(brief.budget)

        # Risk score (1-10, lower is better)
        risk = self._calculate_risk(text, brief)

        # Estimated hours
        est_hours = self._estimate_hours(text, brief)

        # Effective rate
        effective_rate = brief.budget / max(est_hours, 0.5)

        # Scam indicators and advisory flags
        scam_indicators = self._check_scam(text)
        flags = self._get_flags(text, brief, effective_rate)

        return JobScore(
            job_id=brief.id,
            fit=fit,
            pay=pay,
            risk=risk,
            est_hours=est_hours,
            effective_rate=effective_rate,
            flags=flags,
            is_scam_risk=bool(scam_indicators),
            scam_indicators=scam_indicators,
        )

    def _calculate_fit(self, text: str) -> int:
        score = 5  # baseline
        skill_keywords = {
            "excel": 3,
            "spreadsheet": 2,
            "data clean": 3,
            "duplicate": 2,
            "landing page": 3,
            "html": 2,
            "css": 2,
            "javascript": 2,
            "web": 2,
            "blog": 2,
            "article": 2,
            "content": 2,
            "writing": 2,
            "python": 1,
            "pandas": 2,
        }
        for kw, pts in skill_keywords.items():
            if kw in text:
                score += pts
        return min(10, max(1, score))

    def _calculate_pay(self, budget: float) -> int:
        """Pay score based on budget relative to a minimum viable project."""
        thresholds = ((300, 9), (200, 8), (150, 7), (100, 6), (75, 5), (50, 4), (30, 3))
        for threshold, points in thresholds:
            if budget >= threshold:
                return points
        return 2

    def _calculate_risk(self, text: str, brief: JobBrief) -> int:
        risk = 3  # baseline low

        # Vague brief
        if len(text) < 100:
            risk += 2
        if "detail" not in text and "specific" not in text:
            risk += 1

        # Tight deadline
        if brief.deadline_days <= 2:
            risk += 2
        elif brief.deadline_days <= 4:
            risk += 1

        # Scope creep indicators
        if "unlimited" in text or "revision" in text:
            risk += 1

        # A six-figure budget for a one-person job is a typo or a lure, not a windfall.
        if brief.budget >= 100_000:
            risk += 2

        return min(10, max(1, risk))

    def _estimate_hours(self, text: str, brief: JobBrief) -> float:
        # Base estimates by job type
        if "excel" in text or "spreadsheet" in text or "data clean" in text:
            rows = self._extract_number(text, "row") or 5000
            return max(1.5, rows / 2000)  # ~2000 rows/hr

        if "landing page" in text or "html" in text:
            return 5.0  # standard landing page

        if "blog" in text or "article" in text:
            words = self._extract_number(text, "word") or 800
            # Try to find count of posts/articles
            count = self._extract_number(text, "post") or self._extract_number(text, "article") or 1
            # Also check for leading number like "10 blog posts" or "Need 10 blog"
            if count == 1:
                import re

                # Pattern: "Need 10 blog", "10 blog posts", "Write 5 articles"
                match = re.search(r"(\d+)\s*(blog|post|article)", text, re.IGNORECASE)
                if match:
                    count = int(match.group(1))
            total_words = words * count
            return max(2.0, total_words / 500)  # ~500 words/hr

        return 4.0  # default

    def _extract_number(self, text: str, keyword: str) -> Optional[int]:
        pattern = rf"(\d+(?:,\d+)*)\s*{keyword}"
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return int(match.group(1).replace(",", ""))
        return None

    def _get_flags(self, text: str, brief: JobBrief, effective_rate: float = 0.0) -> list[str]:
        flags = []
        if len(text) < 150:
            flags.append("Vague brief - missing details")
        if brief.deadline_days <= 2:
            flags.append("Tight deadline")
        if brief.budget < 50:
            flags.append("Low budget")
        if "urgent" in text or "asap" in text:
            flags.append("Urgent language")
        if brief.budget >= 100_000:
            flags.append("Suspicious budget - verify the client before quoting")
        if effective_rate >= self.profile.min_hourly_rate * 25:
            flags.append("Unusually high rate for the scope - verify the budget")
        return flags

    def _check_scam(self, text: str) -> list[str]:
        """Return every scam indicator found in the brief (empty list = none)."""
        scam_indicators = [
            "upfront payment",
            "upfront fee",
            "pay upfront",
            "pay first",
            "pay before",
            "send money",
            "processing fee",
            "registration fee",
            "advance payment",
            "personal information",
            "ssn",
            "social security",
            "bank account",
            "bank details",
            "credit card",
            "passport",
            "government id",
            "off platform",
            "off-platform",
            "telegram",
            "whatsapp",
            "skype",
            "google hangouts",
            "direct deposit",
            "wire transfer",
            "western union",
            "moneygram",
            "gift card",
            "seed phrase",
            "crypto wallet",
        ]
        return [indicator for indicator in scam_indicators if indicator in text]


class ProposalWriterAgent(BaseAgent):
    """Writes personalized proposals under 150 words."""

    def run(self, jobs: list[Job]) -> dict[str, Proposal]:
        proposals = {}
        for job in jobs:
            if not job.decision or not job.decision.go:
                continue
            proposal = self._write_proposal(job)
            proposals[job.brief.id] = proposal
            job.proposal = proposal
        return proposals

    def _write_proposal(self, job: Job) -> Proposal:
        brief = job.brief
        kind = job_kind(brief)

        if kind == "excel":
            content = self._excel_proposal(brief)
            questions = [
                "Can you share a 20-row sample so I can see the exact issues?",
                "Should I delete or flag rows with missing critical fields?",
            ]
        elif kind == "landing":
            content = self._landing_page_proposal(brief)
            questions = [
                "Do you have final copy and images, or should I use placeholders?",
                "Is a static HTML/CSS/JS page fine, or do you need a CMS?",
            ]
        elif kind == "blog":
            content = self._blog_proposal(brief)
            questions = [
                "Do you have topic keywords or should I research them?",
                "What's the target audience and preferred tone?",
            ]
        else:
            content = self._generic_proposal(brief)
            questions = [
                "Can you share more details about the expected deliverables?",
                "Do you have any examples or references for the style you want?",
            ]

        word_count = len(content.split())
        return Proposal(
            job_id=brief.id, content=content, clarifying_questions=questions, word_count=word_count
        )

    def _excel_proposal(self, brief: JobBrief) -> str:
        # Only claim tooling the user actually listed in their profile.
        skills = {skill.lower() for skill in self.profile.skills}
        tooling = ""
        if "pandas" in skills or "python" in skills:
            tooling = " (Excel formulas, plus a script for the heavy passes)"
        rows = requested_rows(brief)
        return (
            f"Hi, I can clean your spreadsheet{_rows_phrase(rows)} — remove duplicates, "
            f"standardize dates and formatting, fix formulas, and return a tidy file"
            f"{tooling}.\n\n"
            f"Plan: 1) Quick audit, 2) De-dupe & normalize, 3) Validate counts, 4) Deliver clean .xlsx.\n\n"
            f"Price: ${brief.budget:.0f} flat. Timeline: 24–48 hours from your go-ahead.\n\n"
            f"Please share a 20-row sample so I can confirm scope. Thanks!"
        )

    def _landing_page_proposal(self, brief: JobBrief) -> str:
        return (
            f"Hi, I'll build a clean, mobile-friendly one-page site — "
            f"HTML/CSS/JS, no framework bloat, loads fast. Includes hero, menu/grid, "
            f"about, contact form (Formspree), and your photos.\n\n"
            f"Plan: 1) Clarify sections & copy, 2) Build & share staging link, "
            f"3) Two tweak rounds, 4) Hand off code + deploy guide.\n\n"
            f"Price: ${brief.budget:.0f} flat. Timeline: 3–4 days after I receive content.\n\n"
            f"Do you have copy/images ready? Best, [Your Name]"
        )

    def _blog_proposal(self, brief: JobBrief) -> str:
        # No claimed niches, beats or clients: the profile holds no proof of them.
        count, words = requested_blog_plan(brief)
        return (
            f"Hi, I'll write your {count} post{'s' if count != 1 else ''} at about "
            f"{words:,} words each — researched, SEO-friendly, in the voice you describe.\n\n"
            f"Plan: 1) Topic approval, 2) Outline + keywords, 3) Draft, 4) One revision.\n\n"
            f"Price: ${brief.budget:.0f} flat. Timeline: {brief.deadline_days} days.\n\n"
            f"Any specific topics or keywords? Thanks!"
        )

    def _generic_proposal(self, brief: JobBrief) -> str:
        return (
            f"Hi, I can handle this project. Relevant skills: {', '.join(self.profile.skills[:4])}.\n\n"
            f"Plan: 1) Clarify scope, 2) Execute, 3) Review, 4) Deliver.\n\n"
            f"Price: ${brief.budget:.0f}. Timeline: {brief.deadline_days} days.\n\n"
            f"Let me know if you have questions."
        )


class ManagerAgent(BaseAgent):
    """Breaks jobs into tasks and tracks deadlines."""

    def run(self, jobs: list[Job]) -> dict[str, list[Task]]:
        task_plans = {}
        for job in jobs:
            if not job.decision or not job.decision.go:
                continue
            tasks = self._create_tasks(job)
            task_plans[job.brief.id] = tasks
            job.tasks = tasks
            job.status = JobStatus.IN_PROGRESS
        return task_plans

    def _create_tasks(self, job: Job) -> list[Task]:
        brief = job.brief
        start = datetime.now()
        kind = job_kind(brief)

        if kind == "excel":
            return self._excel_tasks(job, start, brief.deadline_days)
        if kind == "landing":
            return self._landing_page_tasks(job, start, brief.deadline_days)
        if kind == "blog":
            return self._blog_tasks(job, start, brief.deadline_days)
        return self._generic_tasks(job, start, brief.deadline_days)

    def _schedule(
        self, job: Job, start: datetime, deadline_days: int, specs: list[tuple[str, float]]
    ) -> list[Task]:
        """Spread tasks across the brief's window in proportion to their effort.

        Every task lands strictly after the previous one and no later than the
        brief's own deadline, even when the window is a single day.
        """
        window = timedelta(days=max(1, deadline_days))
        total_hours = sum(hours for _, hours in specs) or 1.0
        elapsed = 0.0
        tasks = []
        for index, (description, hours) in enumerate(specs, start=1):
            elapsed += hours
            tasks.append(
                Task(
                    id=f"{job.brief.id}-{index}",
                    job_id=job.brief.id,
                    description=description,
                    est_hours=hours,
                    deadline=start + window * (elapsed / total_hours),
                )
            )
        return tasks

    def _excel_tasks(self, job: Job, start: datetime, deadline_days: int) -> list[Task]:
        return self._schedule(
            job,
            start,
            deadline_days,
            [
                ("Receive file & audit sample", 0.25),
                ("Remove exact duplicates", 0.5),
                ("Standardize date formats", 0.5),
                ("Normalize text (case, trim)", 0.5),
                ("Flag rows with missing data", 0.25),
                ("Validate totals & deliver files", 0.5),
            ],
        )

    def _landing_page_tasks(self, job: Job, start: datetime, deadline_days: int) -> list[Task]:
        return self._schedule(
            job,
            start,
            deadline_days,
            [
                ("Collect copy, images, brand colors", 0.5),
                ("Wireframe sections (mobile-first)", 0.5),
                ("Build HTML/CSS/JS (hero, menu, about, contact)", 2.5),
                ("Deploy to staging (Netlify/Vercel)", 0.5),
                ("Round 1 revisions", 0.5),
                ("Round 2 revisions & final hand-off", 0.5),
            ],
        )

    def _blog_tasks(self, job: Job, start: datetime, deadline_days: int) -> list[Task]:
        count, words = requested_blog_plan(job.brief)
        per_post = max(0.5, words / 500)
        specs = [("Topic research & approval", 1.0)]
        specs += [(f"Draft post {i} ({words:,} words)", per_post) for i in range(1, count + 1)]
        specs.append(("Final review & delivery", 1.0))
        return self._schedule(job, start, deadline_days, specs)

    def _generic_tasks(self, job: Job, start: datetime, deadline_days: int) -> list[Task]:
        return self._schedule(
            job,
            start,
            deadline_days,
            [
                ("Clarify scope & requirements", 0.5),
                ("Execute work", 3.0),
                ("Review & deliver", 0.5),
            ],
        )


class DeliveryAgent(BaseAgent):
    """Produces actual work deliverables."""

    def run(self, job: Job) -> Delivery:
        kind = job_kind(job.brief)

        if kind == "excel":
            delivery = self._deliver_excel_cleaning(job)
        elif kind == "landing":
            delivery = self._deliver_landing_page(job)
        elif kind == "blog":
            delivery = self._deliver_blog_post(job)
        else:
            delivery = self._deliver_generic(job)

        job.delivery = delivery
        job.status = JobStatus.DELIVERED
        return delivery

    def _deliver_excel_cleaning(self, job: Job) -> Delivery:
        # Row counts come from the brief, so the claim and the request agree.
        requested = requested_rows(job.brief)
        assumed = requested is None
        rows = requested or 5000
        duplicate_rows = max(1, round(rows * 0.16))
        flagged_rows = max(1, round(rows * 0.01))
        clean_rows = max(0, rows - duplicate_rows - flagged_rows)
        hours = max(1.5, rows / 2000)

        content = (
            "**Excel Cleaning Complete**\n\n"
            "**Cleaning Rules Applied:**\n"
            "1. Removed exact duplicate rows (kept first occurrence)\n"
            "2. Standardized all dates to ISO format (YYYY-MM-DD)\n"
            "3. Normalized text columns to Title Case, trimmed whitespace\n"
            "4. Formatted numbers to 2 decimal places\n"
            "5. Moved rows with missing emails to a separate 'Review' sheet\n\n"
            f"**Input:** {rows:,} rows"
            + (" (row count not stated in the brief; assumed)\n\n" if assumed else "\n\n")
            + "**Illustrative sample (before → after):**\n\n"
            "| ID | Date | Category | Amount | Email |\n"
            "|----|------|----------|--------|-------|\n"
            "| 1 | 01/15/2024 | BREADS | 12.5 | john@mail.com |\n"
            "| 2 | 15-01-2024 | breads | 12.50 | john@mail.com |\n"
            "| 3 | 2024.01.20 | PASTRIES | 8.00 | jane@mail.com |\n"
            "| 4 | 01/20/2024 | PASTRIES | 8 | (blank) |\n\n"
            f"**After — Clean Sheet ({clean_rows:,} rows):**\n"
            "| ID | Date | Category | Amount | Email |\n"
            "|----|------|----------|--------|-------|\n"
            "| 1 | 2024-01-15 | Breads | 12.50 | john@mail.com |\n"
            "| 3 | 2024-01-20 | Pastries | 8.00 | jane@mail.com |\n\n"
            f"**After — Review Sheet ({flagged_rows:,} flagged rows):**\n"
            "| ID | Date | Category | Amount | Email | Issue |\n"
            "|----|------|----------|--------|-------|-------|\n"
            "| 4 | 2024-01-20 | Pastries | 8.00 | | Missing email |\n\n"
            f"**Summary:** {rows:,} input rows → {clean_rows:,} clean rows + "
            f"{flagged_rows:,} flagged for review ({duplicate_rows:,} duplicates removed).\n"
            f"**Logged hours:** {hours:.1f}"
        )

        files = {
            "cleaned_data.xlsx": f"[Binary Excel file - {clean_rows:,} rows, cleaned]",
            "review_items.xlsx": f"[Binary Excel file - {flagged_rows:,} rows flagged for review]",
            "cleaning_log.txt": (
                f"Duplicate removal: {duplicate_rows:,} rows\n"
                "Date standardization: 3 formats → 1\n"
                "Text normalization: 12 columns\n"
                f"Missing data flags: {flagged_rows:,} rows"
            ),
        }

        return Delivery(
            job_id=job.brief.id,
            content=content,
            files=files,
            hours_spent=hours,
            notes="Delivered 2 files: main cleaned data + review sheet",
        )

    def _deliver_landing_page(self, job: Job) -> Delivery:
        html_code = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Your Business — Landing Page</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&display=swap" rel="stylesheet">
  <style>
    :root { --bg:#fffaf5; --ink:#2d2d2d; --accent:#c47a3a; --card:#fff; }
    * { box-sizing:border-box; margin:0; padding:0; }
    body { font-family:Inter,sans-serif; background:var(--bg); color:var(--ink); line-height:1.6; }
    .container { max-width:960px; margin:0 auto; padding:0 1.5rem; }
    header { padding:4rem 0 2rem; text-align:center; }
    h1 { font-size:clamp(2rem,5vw,3.5rem); font-weight:600; color:var(--accent); }
    .tagline { font-size:1.25rem; opacity:0.8; margin-top:0.5rem; }
    section { padding:3rem 0; }
    .grid { display:grid; gap:1.5rem; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); }
    .card { background:var(--card); border-radius:12px; padding:1.5rem; box-shadow:0 4px 12px rgba(0,0,0,0.06); }
    .card img { width:100%; height:180px; object-fit:cover; border-radius:8px; }
    .price { color:var(--accent); font-weight:600; font-size:1.1rem; }
    form { display:grid; gap:1rem; max-width:480px; }
    input, textarea { padding:0.75rem; border:1px solid #ddd; border-radius:8px; font:inherit; }
    button { background:var(--accent); color:#fff; border:none; padding:0.85rem; border-radius:8px; font-weight:600; cursor:pointer; }
    button:hover { filter:brightness(1.1); }
    footer { text-align:center; padding:2rem; font-size:0.875rem; opacity:0.6; }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <h1>Your Business</h1>
      <p class="tagline">One line about the business goes here.</p>
    </header>
    <section id="menu">
      <h2 style="text-align:center;margin-bottom:1.5rem;">Sample Items — Replace With The Client's</h2>
      <div class="grid" id="menu-grid"></div>
    </section>
    <section id="about">
      <div class="card">
        <h3>About</h3>
        <p>Replace this paragraph with the client's own story. No company details were supplied in the brief, so none were invented.</p>
      </div>
    </section>
    <section id="contact">
      <h2 style="text-align:center;margin-bottom:1.5rem;">Get in Touch</h2>
      <form id="contact-form" action="https://formspree.io/f/your-id" method="POST">
        <input type="text" name="name" placeholder="Your name" required>
        <input type="email" name="email" placeholder="Email" required>
        <textarea name="message" rows="4" placeholder="Message" required></textarea>
        <button type="submit">Send</button>
      </form>
    </section>
  </div>
  <footer>© Your Business. Template built with care.</footer>
  <script>
    const menu = [
      {name:"Sourdough Loaf", desc:"Classic country loaf, open crumb", price:"$8.00", img:"https://picsum.photos/seed/sourdough/400/300"},
      {name:"Croissant", desc:"Buttery, flaky, 24hr fermented", price:"$4.50", img:"https://picsum.photos/seed/croissant/400/300"},
      {name:"Cinnamon Roll", desc:"Cream cheese frosting, warm spices", price:"$5.00", img:"https://picsum.photos/seed/cinnamon/400/300"},
      {name:"Rye Bread", desc:"Dense, nutty, perfect for sandwiches", price:"$7.50", img:"https://picsum.photos/seed/rye/400/300"},
    ];
    const grid = document.getElementById('menu-grid');
    menu.forEach(item => {
      grid.innerHTML += `<article class="card"><img src="${item.img}" alt="${item.name}"><h4>${item.name}</h4><p>${item.desc}</p><span class="price">${item.price}</span></article>`;
    });
  </script>
</body>
</html>"""

        content = """**Landing Page Delivered**

**Features:**
- Single-file HTML (no build step, deploys anywhere)
- Mobile-first responsive design (CSS Grid + clamp())
- Semantic HTML5, accessible form with Formspree integration
- Vanilla JS for dynamic menu rendering (easy to edit)
- Custom properties for easy theming
- Fast loading: no external JS frameworks, only Google Fonts

**Sections:** Hero, Item Grid (4 samples), About, Contact Form

**Who supplies the words:** the client does. Brand name, tagline, about text and products are placeholders that were not described in the brief, so nothing was invented. Fill them in before publishing.

**Deploy:** Drag `index.html` to Netlify/Vercel/GitHub Pages. Update Formspree endpoint in form action."""

        files = {
            "index.html": html_code,
            "README.md": (
                "# Landing Page Template\n\n"
                "Drag `index.html` to Netlify/Vercel to deploy.\n\n"
                "Edit sample items in the `<script>` section at the bottom.\n"
                'Update the Formspree endpoint in `<form action="...">`.\n'
                "Replace the placeholder brand name, tagline and about text.\n"
            ),
        }

        return Delivery(
            job_id=job.brief.id,
            content=content,
            files=files,
            hours_spent=5.0,
            notes="Single-file static site, ready to deploy",
        )

    def _deliver_blog_post(self, job: Job) -> Delivery:
        count, words = requested_blog_plan(job.brief)
        hours = max(1.5, count * words / 500)
        content = f"""**Sample draft — 1 of {count}: "5 Morning Habits That Transform Your Fitness Journey"**

**Word Count:** {words:,} words

**Note:** the topic below is a writing sample. Replace it with the client's subject before sending.

**Keywords:** morning routine, fitness habits, consistency, workout motivation

---

Starting your day with intention sets the tone for everything that follows. Research shows that people who exercise in the morning are more consistent — but it's not just about willpower. It's about systems.

**1. Prepare the Night Before**
Lay out your clothes, fill your water bottle, queue your playlist. Decision fatigue is real; eliminate morning choices.

**2. Hydrate First**
Before coffee, drink 16oz of water. Overnight dehydration impacts performance more than you think.

**3. Move for 5 Minutes**
Not a full workout. Just movement: stretching, bodyweight squats, a walk. This signals to your brain: "We're active now."

**4. Eat Something Simple**
A banana, toast with peanut butter, a protein shake. Fuel the work, don't overthink it.

**5. Track One Thing**
Not everything. One metric: did you show up? Consistency compounds.

---

The best routine is the one you'll actually do. Start with one habit. Add the next when it's automatic."

**Deliverables:** {count} posts in .docx format, keyword list, meta descriptions."""

        files = {
            f"post_{index:02d}.docx": f"[Word document - {words:,} words]"
            for index in range(1, count + 1)
        }
        files["keyword_research.csv"] = "[CSV with 50+ keywords, volume, difficulty]"
        files["meta_descriptions.txt"] = f"[{count} meta descriptions, 150-160 chars each]"

        return Delivery(
            job_id=job.brief.id,
            content=content,
            files=files,
            hours_spent=hours,
            notes=f"All {count} posts delivered with SEO research",
        )

    def _deliver_generic(self, job: Job) -> Delivery:
        return Delivery(
            job_id=job.brief.id,
            content="**Work Complete**\n\nDeliverables provided as agreed. See attached files.",
            files={"deliverable.zip": "[Project deliverables]"},
            hours_spent=4.0,
            notes="Generic delivery",
        )


class QAReviewerAgent(BaseAgent):
    """Reviews deliverables against the brief. Max 2 revision rounds."""

    def run(self, job: Job) -> QAResult:
        if not job.delivery:
            return QAResult(job_id=job.brief.id, passed=False, notes=["No delivery to review"])

        kind = job_kind(job.brief)

        if kind == "excel":
            passed, notes = self._qa_excel(job)
        elif kind == "landing":
            passed, notes = self._qa_landing_page(job)
        elif kind == "blog":
            passed, notes = self._qa_blog(job)
        else:
            passed, notes = True, ["Generic delivery - manual review needed"]

        result = QAResult(
            job_id=job.brief.id, passed=passed, notes=notes, revision_number=job.revision_count
        )
        job.qa_result = result

        if passed:
            job.status = JobStatus.APPROVED
        else:
            job.status = JobStatus.REVISION_REQUESTED
            job.revision_count += 1

        return result

    @staticmethod
    def _checks_pass(notes: list[str]) -> bool:
        return not any(note.startswith(("Missing", "Mismatch")) for note in notes)

    def _qa_excel(self, job: Job) -> tuple[bool, list[str]]:
        notes: list[str] = []
        content = job.delivery.content
        lowered = content.lower()
        flat = content.replace(",", "")

        if "duplicate" not in lowered:
            notes.append("Missing: duplicate removal confirmation")
        if "date" not in lowered:
            notes.append("Missing: date standardization confirmation")
        if "review" not in lowered and "flag" not in lowered:
            notes.append("Missing: handling of problematic rows")

        expected_rows = requested_rows(job.brief)
        if expected_rows is None:
            notes.append("Brief stated no row count - verify manually")
        elif str(expected_rows) not in flat:
            notes.append(
                f"Mismatch: brief asks for {expected_rows:,} rows, delivery never reports them"
            )
        else:
            notes.append(f"Row count matches the brief ({expected_rows:,})")

        return self._checks_pass(notes), notes

    def _qa_landing_page(self, job: Job) -> tuple[bool, list[str]]:
        notes: list[str] = []
        content = job.delivery.content
        lowered = content.lower()

        html_files = [name for name in job.delivery.files if name.endswith(".html")]
        if not html_files:
            notes.append("Missing: HTML file")
        else:
            page = job.delivery.files[html_files[0]].lower()
            if "<!doctype html" not in page:
                notes.append("Missing: HTML doctype")
            if "viewport" not in page:
                notes.append("Missing: mobile viewport meta tag")
            if "<form" not in page:
                notes.append("Missing: contact form markup")
            if "javascript:alert" in page or "<script>alert" in page:
                notes.append("Mismatch: unexpected inline script in delivered page")
            else:
                notes.append("HTML structure, viewport and form verified")

        if "responsive" not in lowered and "mobile" not in lowered:
            notes.append("Missing: mobile/responsive confirmation")
        if "form" not in lowered:
            notes.append("Missing: contact form confirmation")
        if "placeholder" not in lowered and "replace" not in lowered:
            notes.append("Missing: note that copy is the client's to supply")

        return self._checks_pass(notes), notes

    def _qa_blog(self, job: Job) -> tuple[bool, list[str]]:
        notes: list[str] = []
        content = job.delivery.content
        expected_count, expected_words = requested_blog_plan(job.brief)

        delivered = [name for name in job.delivery.files if name.endswith(".docx")]
        if len(delivered) != expected_count:
            notes.append(
                f"Mismatch: brief asks for {expected_count} posts, delivery has {len(delivered)}"
            )
        else:
            notes.append(f"Post count matches the brief ({expected_count})")

        if f"{expected_words:,}" not in content and str(expected_words) not in content:
            notes.append(
                f"Mismatch: brief asks for {expected_words:,} words per post, delivery never says so"
            )
        else:
            notes.append(f"Word count matches the brief ({expected_words:,} per post)")

        if "keyword" not in content.lower():
            notes.append("Missing: keyword research mention")

        return self._checks_pass(notes), notes

    def can_revise(self, job: Job) -> bool:
        return job.revision_count < 2


class FinanceAgent(BaseAgent):
    """Tracks hours, price, profit per job."""

    def run(self, job: Job) -> FinanceEntry:
        if not job.delivery:
            return FinanceEntry(
                job_id=job.brief.id,
                budget=job.brief.budget,
                hours_logged=0,
                effective_rate=0,
                profit=0,
                verdict="NOT WORTH IT",
            )

        hours = job.delivery.hours_spent
        budget = job.brief.budget
        effective_rate = budget / max(hours, 0.25)
        profit = budget  # No material costs in this model
        verdict = "WORTH IT" if effective_rate >= self.profile.min_hourly_rate else "NOT WORTH IT"

        entry = FinanceEntry(
            job_id=job.brief.id,
            budget=budget,
            hours_logged=hours,
            effective_rate=effective_rate,
            profit=profit,
            verdict=verdict,
        )
        job.finance = entry
        return entry

    @staticmethod
    def is_billable(job: Job) -> bool:
        """A job counts only when it has finance data and was approved or paid."""
        return job.finance is not None and job.status in (JobStatus.APPROVED, JobStatus.PAID)

    def weekly_summary(self, jobs: list[Job]) -> dict[str, Any]:
        completed = [j for j in jobs if self.is_billable(j)]
        if not completed:
            return {"total_hours": 0, "total_income": 0, "avg_rate": 0, "jobs": 0}

        total_hours = sum(j.finance.hours_logged for j in completed)
        total_income = sum(j.finance.budget for j in completed)
        avg_rate = total_income / max(total_hours, 0.25)

        return {
            "total_hours": total_hours,
            "total_income": total_income,
            "avg_rate": avg_rate,
            "jobs": len(completed),
            "per_job": [
                {
                    "id": j.brief.id,
                    "title": j.brief.title[:40],
                    "hours": j.finance.hours_logged,
                    "budget": j.finance.budget,
                    "rate": j.finance.effective_rate,
                    "verdict": j.finance.verdict,
                }
                for j in completed
            ],
        }


class DirectorAgent(BaseAgent):
    """Generates weekly report."""

    def run(self, jobs: list[Job], finance: FinanceAgent) -> WeeklyReport:
        summary = finance.weekly_summary(jobs)
        completed = [j for j in jobs if j.finance]

        worked = []
        failed = []
        changes = []

        for job in completed:
            if job.finance.verdict == "WORTH IT":
                worked.append(
                    f"{job.brief.title[:30]}: ${job.finance.budget:.0f} @ ${job.finance.effective_rate:.0f}/hr"
                )
            else:
                failed.append(
                    f"{job.brief.title[:30]}: ${job.finance.effective_rate:.0f}/hr below floor"
                )

        if not worked:
            worked.append("No completed jobs this week")
        if not failed:
            failed.append("No failed jobs")

        # Analyze patterns
        excel_jobs = [
            j
            for j in completed
            if "excel" in j.brief.description.lower() or "data" in j.brief.description.lower()
        ]
        if excel_jobs:
            worked.append("Excel/data cleaning jobs consistently profitable")

        landing_jobs = [j for j in completed if "landing" in j.brief.description.lower()]
        if landing_jobs:
            rates = [j.finance.effective_rate for j in landing_jobs]
            if min(rates) < self.profile.min_hourly_rate * 1.5:
                changes.append("Raise landing page floor to $100 or reduce scope")

        blog_jobs = [
            j
            for j in completed
            if "blog" in j.brief.description.lower() or "article" in j.brief.description.lower()
        ]
        if not blog_jobs:
            changes.append("Pitch blog packages at $0.10+/word to meet rate floor")

        proposals_to_send = max(8, 10 - len(completed))
        monthly_projection = summary["total_income"] * 4 if summary["total_income"] > 0 else 400

        return WeeklyReport(
            week_start=datetime.now() - timedelta(days=7),
            jobs_completed=summary["jobs"],
            total_hours=summary["total_hours"],
            total_income=summary["total_income"],
            avg_effective_rate=summary["avg_rate"],
            what_worked=worked,
            what_failed=failed,
            changes_next_week=changes,
            proposals_to_send=proposals_to_send,
            monthly_projection=monthly_projection,
        )


# Playbook messages for real client interactions
PLAYBOOK_MESSAGES = {
    "A_won_kickoff": "Thanks! I'll start {when}. Quick confirm: (1) {file_needed}, (2) {deadline_confirmed}, (3) {scope_question}. I'll update you by {date}.",
    "B_no_reply_48h": "Hi, just floating this to the top of your inbox. Let me know if you'd like to proceed or have questions. No pressure either way.",
    "B_no_reply_5d": "Haven't heard back, so I'll close this for now. If timing changes, I'm around. Best of luck!",
    "C_lost_rejected": "Thanks for letting me know. One quick question — what would have made this a stronger fit? Helps me improve. Wish you the best.",
    "D_accept": "Can do at ${price} with same scope. Let me know.",
    "D_counter": "Can do ${price} if we {scope_reduction}.",
    "D_decline": "Appreciate the ask. ${price} is my floor for this scope. Happy to trim deliverables if that helps.",
    "E_scope_creep": "Happy to add that! It's outside current scope, so I'd quote ${price} extra and {days} days. Let me know if you want to proceed.",
    "F_revision_r1": "Updated per your notes — {link}. Let me know if further tweaks needed.",
    "F_revision_r2": "Second round done — {link}. This completes included revisions. Further changes at ${rate}/hr.",
    "F_vague_feedback": "Want to nail this. Could you point to 3 specific things to change (e.g., 'header font larger', 'button color #xxx')?",
    "G_client_approves": "Great! Final files: {link}. Payment release appreciated. A quick review on the platform helps a lot. Let me know if you need anything else.",
    "H_changes_after_approval": "That's a new task — I'd quote ${price} and {days} days. Want me to send a quick proposal?",
    "I_late_payment_3d": "Hi, just checking on the payment for {job}. Let me know if there's an issue on your end.",
    "I_late_payment_7d": "Payment is 7 days overdue. Please release or let me know the timeline. Per platform terms, I may need to open a dispute if unresolved.",
    "J_silent_day3": "Delivered on {date}. Let me know if you need tweaks.",
    "J_silent_day7": "No feedback yet — assuming all good. Platform auto-releases in {days} days. Ping me if anything.",
    "K_refund_dispute": "Sorry to hear that. Can you list the specific issues? I'll fix them at no charge. Let's keep communication on the platform per policy.",
    "L_scam_risky": "I only work through the platform with milestone protection. I don't share personal docs or accept off-platform payment. If that works, let's proceed.",
    "M_deadline_tight": "That timeline is tight for quality work. I can do it in {realistic_days} days or add a 25% rush fee for {tight_days} days. Your call.",
    "N_missed_deadline": "Sorry — I've hit a snag and need {extra_time}. New delivery: {new_date}. I'll make it right.",
}
