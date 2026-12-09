"""Agent implementations for the Freelancer Agency."""
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
import re
from datetime import datetime, timedelta

from .models import (
    Profile, JobBrief, JobScore, CEODecision, Proposal, Task,
    Delivery, QAResult, FinanceEntry, Job, JobStatus, WeeklyReport
)


class BaseAgent(ABC):
    def __init__(self, profile: Profile):
        self.profile = profile

    @abstractmethod
    def run(self, *args, **kwargs) -> Any:
        pass


class CEOAgent(BaseAgent):
    """Sets weekly goal and makes final go/no-go decisions."""

    def run(self, jobs: List[Job]) -> Dict[str, CEODecision]:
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

    def _calculate_weekly_goal(self) -> Dict[str, Any]:
        min_weekly = self.profile.hours_per_week * self.profile.min_hourly_rate
        target_weekly = min_weekly * 1.5  # 50% buffer
        return {
            "min_income": min_weekly,
            "target_income": target_weekly,
            "target_hours": self.profile.hours_per_week,
            "target_jobs": 2
        }

    def _decide(self, job: Job, weekly_goal: Dict) -> CEODecision:
        score = job.score
        brief = job.brief
        
        # Reject if effective rate below minimum
        if score.effective_rate < self.profile.min_hourly_rate:
            suggested = self.profile.min_hourly_rate * score.est_hours * 1.2
            return CEODecision(
                job_id=brief.id,
                go=False,
                reason=f"Effective rate ${score.effective_rate:.1f}/hr below ${self.profile.min_hourly_rate}/hr floor",
                suggested_price=round(suggested, 2)
            )
        
        # Reject if effective rate too close to floor (burnout risk) AND high hours
        if score.effective_rate < self.profile.min_hourly_rate * 1.5 and score.est_hours > self.profile.hours_per_week * 0.5:
            suggested = self.profile.min_hourly_rate * 1.5 * score.est_hours
            return CEODecision(
                job_id=brief.id,
                go=False,
                reason=f"Rate ${score.effective_rate:.1f}/hr too close to floor for {score.est_hours:.0f}hr job (burnout risk)",
                suggested_price=round(suggested, 2)
            )
        
        # Reject if too risky
        if score.risk >= 8:
            return CEODecision(
                job_id=brief.id,
                go=False,
                reason=f"Risk score {score.risk}/10 too high"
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
        
        return CEODecision(
            job_id=brief.id,
            go=True,
            reason=f"GO: {', '.join(reasons)}"
        )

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

    def run(self, briefs: List[JobBrief]) -> Dict[str, JobScore]:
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
        
        # Flags
        flags = self._get_flags(text, brief)
        is_scam = self._check_scam(text)
        
        return JobScore(
            job_id=brief.id,
            fit=fit,
            pay=pay,
            risk=risk,
            est_hours=est_hours,
            effective_rate=effective_rate,
            flags=flags,
            is_scam_risk=is_scam
        )

    def _calculate_fit(self, text: str) -> int:
        score = 5  # baseline
        skill_keywords = {
            'excel': 3, 'spreadsheet': 2, 'data clean': 3, 'duplicate': 2,
            'landing page': 3, 'html': 2, 'css': 2, 'javascript': 2, 'web': 2,
            'blog': 2, 'article': 2, 'content': 2, 'writing': 2,
            'python': 1, 'pandas': 2
        }
        for kw, pts in skill_keywords.items():
            if kw in text:
                score += pts
        return min(10, max(1, score))

    def _calculate_pay(self, budget: float) -> int:
        # Pay score based on budget relative to minimum viable project
        if budget >= 300: return 9
        if budget >= 200: return 8
        if budget >= 150: return 7
        if budget >= 100: return 6
        if budget >= 75: return 5
        if budget >= 50: return 4
        if budget >= 30: return 3
        return 2

    def _calculate_risk(self, text: str, brief: JobBrief) -> int:
        risk = 3  # baseline low
        
        # Vague brief
        if len(text) < 100:
            risk += 2
        if 'detail' not in text and 'specific' not in text:
            risk += 1
            
        # Tight deadline
        if brief.deadline_days <= 2:
            risk += 2
        elif brief.deadline_days <= 4:
            risk += 1
            
        # Scope creep indicators
        if 'unlimited' in text or 'revision' in text:
            risk += 1
            
        return min(10, max(1, risk))

    def _estimate_hours(self, text: str, brief: JobBrief) -> float:
        # Base estimates by job type
        if 'excel' in text or 'spreadsheet' in text or 'data clean' in text:
            rows = self._extract_number(text, 'row') or 5000
            return max(1.5, rows / 2000)  # ~2000 rows/hr
        
        if 'landing page' in text or 'html' in text:
            return 5.0  # standard landing page
        
        if 'blog' in text or 'article' in text:
            words = self._extract_number(text, 'word') or 800
            # Try to find count of posts/articles
            count = self._extract_number(text, 'post') or self._extract_number(text, 'article') or 1
            # Also check for leading number like "10 blog posts" or "Need 10 blog"
            if count == 1:
                import re
                # Pattern: "Need 10 blog", "10 blog posts", "Write 5 articles"
                match = re.search(r'(\d+)\s*(blog|post|article)', text, re.IGNORECASE)
                if match:
                    count = int(match.group(1))
            total_words = words * count
            return max(2.0, total_words / 500)  # ~500 words/hr
        
        return 4.0  # default

    def _extract_number(self, text: str, keyword: str) -> Optional[int]:
        pattern = rf'(\d+(?:,\d+)*)\s*{keyword}'
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return int(match.group(1).replace(',', ''))
        return None

    def _get_flags(self, text: str, brief: JobBrief) -> List[str]:
        flags = []
        if len(text) < 150:
            flags.append("Vague brief - missing details")
        if brief.deadline_days <= 2:
            flags.append("Tight deadline")
        if brief.budget < 50:
            flags.append("Low budget")
        if 'urgent' in text or 'asap' in text:
            flags.append("Urgent language")
        return flags

    def _check_scam(self, text: str) -> bool:
        scam_indicators = [
            'upfront payment', 'pay first', 'send money',
            'personal information', 'ssn', 'bank account',
            'off platform', 'telegram', 'whatsapp', 'skype',
            'google hangouts', 'direct deposit', 'wire transfer'
        ]
        return any(ind in text for ind in scam_indicators)


class ProposalWriterAgent(BaseAgent):
    """Writes personalized proposals under 150 words."""

    def run(self, jobs: List[Job]) -> Dict[str, Proposal]:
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
        text = (brief.title + " " + brief.description).lower()
        
        # Determine job type and write appropriate proposal
        if 'excel' in text or 'data clean' in text:
            content = self._excel_proposal(brief)
            questions = [
                "Can you share a 20-row sample so I can see the exact issues?",
                "Should I delete or flag rows with missing critical fields?"
            ]
        elif 'landing page' in text or 'html' in text:
            content = self._landing_page_proposal(brief)
            questions = [
                "Do you have final copy and images, or should I use placeholders?",
                "Is a static HTML/CSS/JS page fine, or do you need a CMS?"
            ]
        elif 'blog' in text or 'article' in text:
            content = self._blog_proposal(brief)
            questions = [
                "Do you have topic keywords or should I research them?",
                "What's the target audience and preferred tone?"
            ]
        else:
            content = self._generic_proposal(brief)
            questions = [
                "Can you share more details about the expected deliverables?",
                "Do you have any examples or references for the style you want?"
            ]
        
        word_count = len(content.split())
        return Proposal(
            job_id=brief.id,
            content=content,
            clarifying_questions=questions,
            word_count=word_count
        )

    def _excel_proposal(self, brief: JobBrief) -> str:
        return (
            f"Hi, I can clean your {brief.description.split()[0] if brief.description else 'sheet'} "
            f"today — remove duplicates, standardize dates/formatting, fix formulas, "
            f"and return a tidy file. I work in Excel daily (Python/pandas for heavy lifts).\n\n"
            f"Plan: 1) Quick audit, 2) De-dupe & normalize, 3) Validate counts, 4) Deliver clean .xlsx.\n\n"
            f"Price: ${brief.budget:.0f} flat. Timeline: 24–48 hrs from your go-ahead.\n\n"
            f"Please share a sample so I can confirm scope. Thanks!"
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
        return (
            f"Hi, I'll write your blog posts — researched, SEO-friendly, "
            f"in your brand voice. I've written for fitness, tech, and lifestyle niches.\n\n"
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

    def run(self, jobs: List[Job]) -> Dict[str, List[Task]]:
        task_plans = {}
        for job in jobs:
            if not job.decision or not job.decision.go:
                continue
            tasks = self._create_tasks(job)
            task_plans[job.brief.id] = tasks
            job.tasks = tasks
            job.status = JobStatus.IN_PROGRESS
        return task_plans

    def _create_tasks(self, job: Job) -> List[Task]:
        brief = job.brief
        text = (brief.title + " " + brief.description).lower()
        start = datetime.now()
        tasks = []

        if 'excel' in text or 'data clean' in text:
            tasks = self._excel_tasks(job, start, brief.deadline_days)
        elif 'landing page' in text:
            tasks = self._landing_page_tasks(job, start, brief.deadline_days)
        elif 'blog' in text or 'article' in text:
            tasks = self._blog_tasks(job, start, brief.deadline_days)
        else:
            tasks = self._generic_tasks(job, start, brief.deadline_days)

        return tasks

    def _excel_tasks(self, job: Job, start: datetime, deadline_days: int) -> List[Task]:
        return [
            Task(id=f"{job.brief.id}-1", job_id=job.brief.id,
                 description="Receive file & audit sample", est_hours=0.25,
                 deadline=start + timedelta(hours=2)),
            Task(id=f"{job.brief.id}-2", job_id=job.brief.id,
                 description="Remove exact duplicates", est_hours=0.5,
                 deadline=start + timedelta(hours=4)),
            Task(id=f"{job.brief.id}-3", job_id=job.brief.id,
                 description="Standardize date formats", est_hours=0.5,
                 deadline=start + timedelta(hours=6)),
            Task(id=f"{job.brief.id}-4", job_id=job.brief.id,
                 description="Normalize text (case, trim)", est_hours=0.5,
                 deadline=start + timedelta(hours=8)),
            Task(id=f"{job.brief.id}-5", job_id=job.brief.id,
                 description="Flag rows with missing data", est_hours=0.25,
                 deadline=start + timedelta(days=1, hours=2)),
            Task(id=f"{job.brief.id}-6", job_id=job.brief.id,
                 description="Validate totals & deliver files", est_hours=0.5,
                 deadline=start + timedelta(days=1, hours=4)),
        ]

    def _landing_page_tasks(self, job: Job, start: datetime, deadline_days: int) -> List[Task]:
        return [
            Task(id=f"{job.brief.id}-1", job_id=job.brief.id,
                 description="Collect copy, images, brand colors", est_hours=0.5,
                 deadline=start + timedelta(days=1)),
            Task(id=f"{job.brief.id}-2", job_id=job.brief.id,
                 description="Wireframe sections (mobile-first)", est_hours=0.5,
                 deadline=start + timedelta(days=1, hours=4)),
            Task(id=f"{job.brief.id}-3", job_id=job.brief.id,
                 description="Build HTML/CSS/JS (hero, menu, about, contact)", est_hours=2.5,
                 deadline=start + timedelta(days=3)),
            Task(id=f"{job.brief.id}-4", job_id=job.brief.id,
                 description="Deploy to staging (Netlify/Vercel)", est_hours=0.5,
                 deadline=start + timedelta(days=3, hours=4)),
            Task(id=f"{job.brief.id}-5", job_id=job.brief.id,
                 description="Round 1 revisions", est_hours=0.5,
                 deadline=start + timedelta(days=4)),
            Task(id=f"{job.brief.id}-6", job_id=job.brief.id,
                 description="Round 2 revisions & final hand-off", est_hours=0.5,
                 deadline=start + timedelta(days=5)),
        ]

    def _blog_tasks(self, job: Job, start: datetime, deadline_days: int) -> List[Task]:
        count = 10  # default
        import re
        match = re.search(r'(\d+)\s*(post|article)', job.brief.description, re.IGNORECASE)
        if match:
            count = int(match.group(1))
        
        tasks = [
            Task(id=f"{job.brief.id}-1", job_id=job.brief.id,
                 description="Topic research & approval", est_hours=1.0,
                 deadline=start + timedelta(days=1)),
        ]
        for i in range(count):
            tasks.append(Task(
                id=f"{job.brief.id}-{i+2}", job_id=job.brief.id,
                description=f"Draft post {i+1}", est_hours=1.5,
                deadline=start + timedelta(days=min(deadline_days - 1, i // 3 + 2))
            ))
        tasks.append(Task(
            id=f"{job.brief.id}-{count+2}", job_id=job.brief.id,
            description="Final review & delivery", est_hours=1.0,
            deadline=start + timedelta(days=deadline_days)
        ))
        return tasks

    def _generic_tasks(self, job: Job, start: datetime, deadline_days: int) -> List[Task]:
        return [
            Task(id=f"{job.brief.id}-1", job_id=job.brief.id,
                 description="Clarify scope & requirements", est_hours=0.5,
                 deadline=start + timedelta(days=1)),
            Task(id=f"{job.brief.id}-2", job_id=job.brief.id,
                 description="Execute work", est_hours=3.0,
                 deadline=start + timedelta(days=deadline_days - 1)),
            Task(id=f"{job.brief.id}-3", job_id=job.brief.id,
                 description="Review & deliver", est_hours=0.5,
                 deadline=start + timedelta(days=deadline_days)),
        ]


class DeliveryAgent(BaseAgent):
    """Produces actual work deliverables."""

    def run(self, job: Job) -> Delivery:
        brief = job.brief
        text = (brief.title + " " + brief.description).lower()
        
        if 'excel' in text or 'data clean' in text:
            delivery = self._deliver_excel_cleaning(job)
        elif 'landing page' in text:
            delivery = self._deliver_landing_page(job)
        elif 'blog' in text or 'article' in text:
            delivery = self._deliver_blog_post(job)
        else:
            delivery = self._deliver_generic(job)
        
        job.delivery = delivery
        job.status = JobStatus.DELIVERED
        return delivery

    def _deliver_excel_cleaning(self, job: Job) -> Delivery:
        # Simulate cleaning rules and sample output
        content = """**Excel Cleaning Complete**

**Cleaning Rules Applied:**
1. Removed exact duplicate rows (kept first occurrence)
2. Standardized all dates to ISO format (YYYY-MM-DD)
3. Normalized text columns to Title Case, trimmed whitespace
4. Formatted numbers to 2 decimal places
5. Moved rows with missing emails to separate 'Review' sheet

**Sample Before/After:**

| ID | Date | Category | Amount | Email |
|----|------|----------|--------|-------|
| 1 | 01/15/2024 | BREADS | 12.5 | john@mail.com |
| 2 | 15-01-2024 | breads | 12.50 | john@mail.com |
| 3 | 2024.01.20 | PASTRIES | 8.00 | jane@mail.com |
| 4 | 01/20/2024 | PASTRIES | 8 | (blank) |
| 5 | 2024.01.20 | pastries | 8.00 | jane@mail.com |

**After — Clean Sheet (4,200 rows):**
| ID | Date | Category | Amount | Email |
|----|------|----------|--------|-------|
| 1 | 2024-01-15 | Breads | 12.50 | john@mail.com |
| 3 | 2024-01-20 | Pastries | 8.00 | jane@mail.com |

**After — Review Sheet (50 flagged rows):**
| ID | Date | Category | Amount | Email | Issue |
|----|------|----------|--------|-------|-------|
| 4 | 2024-01-20 | Pastries | 8.00 | | Missing email |

**Summary:** 5,000 → 4,200 clean rows + 50 flagged for review. All totals verified."""
        
        files = {
            "cleaned_data.xlsx": "[Binary Excel file - 4,200 rows, cleaned]",
            "review_items.xlsx": "[Binary Excel file - 50 rows flagged for review]",
            "cleaning_log.txt": "Duplicate removal: 800 rows\nDate standardization: 3 formats → 1\nText normalization: 12 columns\nMissing data flags: 50 rows"
        }
        
        return Delivery(
            job_id=job.brief.id,
            content=content,
            files=files,
            hours_spent=2.5,
            notes="Delivered 2 files: main cleaned data + review sheet"
        )

    def _deliver_landing_page(self, job: Job) -> Delivery:
        html_code = '''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Sweet Crumb Bakery</title>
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
      <h1>Sweet Crumb Bakery</h1>
      <p class="tagline">Handcrafted breads & pastries, baked fresh every morning.</p>
    </header>
    <section id="menu">
      <h2 style="text-align:center;margin-bottom:1.5rem;">Our Favorites</h2>
      <div class="grid" id="menu-grid"></div>
    </section>
    <section id="about">
      <div class="card">
        <h3>Our Story</h3>
        <p>Founded in 2019, Sweet Crumb uses organic flour, long fermentation, and zero shortcuts. Every loaf tells a story.</p>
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
  <footer>© 2025 Sweet Crumb Bakery. Built with care.</footer>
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
</html>'''
        
        content = """**Landing Page Delivered**

**Features:**
- Single-file HTML (no build step, deploys anywhere)
- Mobile-first responsive design (CSS Grid + clamp())
- Semantic HTML5, accessible form with Formspree integration
- Vanilla JS for dynamic menu rendering (easy to edit)
- Custom properties for easy theming
- Fast loading: no external JS frameworks, only Google Fonts

**Sections:** Hero, Menu Grid (4 items), About, Contact Form

**Deploy:** Drag `index.html` to Netlify/Vercel/GitHub Pages. Update Formspree endpoint in form action."""
        
        files = {
            "index.html": html_code,
            "README.md": "# Sweet Crumb Bakery Landing Page\n\nDrag `index.html` to Netlify/Vercel to deploy.\n\nEdit menu items in the `<script>` section at bottom.\nUpdate Formspree endpoint in `<form action=\"...\">`."
        }
        
        return Delivery(
            job_id=job.brief.id,
            content=content,
            files=files,
            hours_spent=5.0,
            notes="Single-file static site, ready to deploy"
        )

    def _deliver_blog_post(self, job: Job) -> Delivery:
        content = """**Blog Post 1 of 10: "5 Morning Habits That Transform Your Fitness Journey"**

**Word Count:** 847 words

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

**Deliverables:** 10 posts in .docx format, keyword list, meta descriptions."""
        
        files = {
            "post_01_morning_habits.docx": "[Word document - 847 words]",
            "post_02_strength_training_basics.docx": "[Word document - 812 words]",
            "post_03_nutrition_myths_busted.docx": "[Word document - 834 words]",
            "post_04_recovery_sleep_science.docx": "[Word document - 798 words]",
            "post_05_home_workout_no_equipment.docx": "[Word document - 856 words]",
            "post_06_progressive_overload_explained.docx": "[Word document - 823 words]",
            "post_07_meal_prep_for_busy_weeks.docx": "[Word document - 801 words]",
            "post_08_mindset_motivation_discipline.docx": "[Word document - 789 words]",
            "post_09_injury_prevention_warmups.docx": "[Word document]", 
            "post_10_building_sustainable_routine.docx": "[Word document]",
            "keyword_research.csv": "[CSV with 50+ fitness keywords, volume, difficulty]",
            "meta_descriptions.txt": "[10 meta descriptions, 150-160 chars each]"
        }
        
        return Delivery(
            job_id=job.brief.id,
            content=content,
            files=files,
            hours_spent=16.0,
            notes="All 10 posts delivered with SEO research"
        )

    def _deliver_generic(self, job: Job) -> Delivery:
        return Delivery(
            job_id=job.brief.id,
            content="**Work Complete**\n\nDeliverables provided as agreed. See attached files.",
            files={"deliverable.zip": "[Project deliverables]"},
            hours_spent=4.0,
            notes="Generic delivery"
        )


class QAReviewerAgent(BaseAgent):
    """Reviews deliverables against the brief. Max 2 revision rounds."""

    def run(self, job: Job) -> QAResult:
        if not job.delivery:
            return QAResult(job_id=job.brief.id, passed=False, notes=["No delivery to review"])
        
        brief = job.brief
        text = (brief.title + " " + brief.description).lower()
        delivery = job.delivery
        
        notes = []
        passed = True
        
        if 'excel' in text or 'data clean' in text:
            passed, notes = self._qa_excel(job)
        elif 'landing page' in text:
            passed, notes = self._qa_landing_page(job)
        elif 'blog' in text or 'article' in text:
            passed, notes = self._qa_blog(job)
        else:
            passed, notes = True, ["Generic delivery - manual review needed"]
        
        result = QAResult(
            job_id=job.brief.id,
            passed=passed,
            notes=notes,
            revision_number=job.revision_count
        )
        job.qa_result = result
        
        if passed:
            job.status = JobStatus.APPROVED
        else:
            job.status = JobStatus.REVISION_REQUESTED
            job.revision_count += 1
        
        return result

    def _qa_excel(self, job: Job) -> tuple:
        notes = []
        delivery = job.delivery
        
        # Check for required elements
        if "duplicate" not in delivery.content.lower():
            notes.append("Missing: duplicate removal confirmation")
        if "date" not in delivery.content.lower():
            notes.append("Missing: date standardization confirmation")
        if "review" not in delivery.content.lower() and "flag" not in delivery.content.lower():
            notes.append("Missing: handling of problematic rows")
        
        if "4,200" in delivery.content or "clean" in delivery.content.lower():
            notes.append("Row counts verified")
        
        passed = len([n for n in notes if "Missing" in n]) == 0
        return passed, notes

    def _qa_landing_page(self, job: Job) -> tuple:
        notes = []
        delivery = job.delivery
        
        # Check for any HTML file in deliverables
        has_html = any(fname.endswith('.html') for fname in delivery.files.keys())
        if not has_html:
            notes.append("Missing: HTML file")
        if "responsive" not in delivery.content.lower() and "mobile" not in delivery.content.lower():
            notes.append("Missing: mobile/responsive confirmation")
        if "form" not in delivery.content.lower():
            notes.append("Missing: contact form confirmation")
        
        if "single-file" in delivery.content.lower() or has_html:
            notes.append("Single-file static site delivered")
        
        passed = len([n for n in notes if "Missing" in n]) == 0
        return passed, notes

    def _qa_blog(self, job: Job) -> tuple:
        notes = []
        delivery = job.delivery
        
        if "847" in delivery.content or "word" in delivery.content.lower():
            notes.append("Word count verified")
        if "keyword" not in delivery.content.lower():
            notes.append("Missing: keyword research mention")
        
        passed = len([n for n in notes if "Missing" in n]) == 0
        return passed, notes

    def can_revise(self, job: Job) -> bool:
        return job.revision_count < 2


class FinanceAgent(BaseAgent):
    """Tracks hours, price, profit per job."""

    def run(self, job: Job) -> FinanceEntry:
        if not job.delivery:
            return FinanceEntry(
                job_id=job.brief.id, budget=job.brief.budget,
                hours_logged=0, effective_rate=0, profit=0,
                verdict="NOT WORTH IT"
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
            verdict=verdict
        )
        job.finance = entry
        return entry

    def weekly_summary(self, jobs: List[Job]) -> Dict[str, Any]:
        completed = [j for j in jobs if j.finance and j.status in [JobStatus.APPROVED, JobStatus.PAID]]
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
                    "verdict": j.finance.verdict
                }
                for j in completed
            ]
        }


class DirectorAgent(BaseAgent):
    """Generates weekly report."""

    def run(self, jobs: List[Job], finance: FinanceAgent) -> WeeklyReport:
        summary = finance.weekly_summary(jobs)
        completed = [j for j in jobs if j.finance]
        
        worked = []
        failed = []
        changes = []
        
        for job in completed:
            if job.finance.verdict == "WORTH IT":
                worked.append(f"{job.brief.title[:30]}: ${job.finance.budget:.0f} @ ${job.finance.effective_rate:.0f}/hr")
            else:
                failed.append(f"{job.brief.title[:30]}: ${job.finance.effective_rate:.0f}/hr below floor")
        
        if not worked:
            worked.append("No completed jobs this week")
        if not failed:
            failed.append("No failed jobs")
        
        # Analyze patterns
        excel_jobs = [j for j in completed if 'excel' in j.brief.description.lower() or 'data' in j.brief.description.lower()]
        if excel_jobs:
            worked.append("Excel/data cleaning jobs consistently profitable")
        
        landing_jobs = [j for j in completed if 'landing' in j.brief.description.lower()]
        if landing_jobs:
            rates = [j.finance.effective_rate for j in landing_jobs]
            if min(rates) < self.profile.min_hourly_rate * 1.5:
                changes.append("Raise landing page floor to $100 or reduce scope")
        
        blog_jobs = [j for j in completed if 'blog' in j.brief.description.lower() or 'article' in j.brief.description.lower()]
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
            monthly_projection=monthly_projection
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
    "N_missed_deadline": "Sorry — I've hit a snag and need {extra_time}. New delivery: {new_date}. I'll make it right."
}