"""Main orchestrator for the Freelancer Agency workflow."""

from enum import Enum
from typing import Any, Optional

from .agents import (
    PLAYBOOK_MESSAGES,
    CEOAgent,
    DeliveryAgent,
    DirectorAgent,
    FinanceAgent,
    JobScoutAgent,
    ManagerAgent,
    ProposalWriterAgent,
    QAReviewerAgent,
    job_kind,
)
from .models import FinanceEntry, Job, JobBrief, JobStatus, Profile, WeeklyReport


class Mode(Enum):
    FULL_SIMULATION = "full_simulation"
    REAL = "real"


class FreelancerAgency:
    """Main agency orchestrator running the complete workflow."""

    def __init__(self, profile: Profile, mode: Mode = Mode.FULL_SIMULATION):
        self.profile = profile
        self.mode = mode
        self.jobs: list[Job] = []
        self._next_job_number = 1

        # Initialize agents
        self.ceo = CEOAgent(profile)
        self.scout = JobScoutAgent(profile)
        self.proposal_writer = ProposalWriterAgent(profile)
        self.manager = ManagerAgent(profile)
        self.delivery = DeliveryAgent(profile)
        self.qa = QAReviewerAgent(profile)
        self.finance = FinanceAgent(profile)
        self.director = DirectorAgent(profile)

    def add_job_briefs(self, briefs_text: list[str]) -> list[Job]:
        """Add job briefs, skipping any brief this agency already holds.

        Submitting the same text twice must not produce a second proposal or a
        second invoice for the same client job. A skipped duplicate consumes no
        id, so the remaining job ids stay contiguous and unique.
        """
        seen = {job.brief.dedupe_key for job in self.jobs}
        for text in briefs_text:
            key = " ".join(text.lower().split())
            if key in seen:
                continue
            seen.add(key)
            brief = JobBrief.from_text(text, job_id=f"job_{self._next_job_number}")
            self.jobs.append(Job(brief=brief))
            self._next_job_number += 1
        return self.jobs

    def run_full_workflow(self) -> dict[str, Any]:
        """Run the complete agency workflow."""
        results = {}

        # Each run starts from briefs, including when the same instance is reused.
        for job in self.jobs:
            job.proposal = None
            job.tasks = []
            job.delivery = None
            job.qa_result = None
            job.revision_count = 0
            job.finance = None

        # STEP 1: CEO sets weekly goal
        print("=" * 60)
        print("STEP 1 - CEO: Weekly Goal")
        print("=" * 60)
        goal_summary = self.ceo.get_weekly_goal_summary()
        print(goal_summary)
        results["weekly_goal"] = goal_summary

        # STEP 2: Scout scores jobs
        print("\n" + "=" * 60)
        print("STEP 2 - SCOUT: Job Scoring")
        print("=" * 60)
        scores = self.scout.run([j.brief for j in self.jobs])
        for job in self.jobs:
            job.score = scores[job.brief.id]
        results["scores"] = self._format_scores()
        self._print_scores_table()

        # STEP 3: CEO decisions
        print("\n" + "=" * 60)
        print("STEP 3 - CEO: GO / NO-GO Decisions")
        print("=" * 60)
        self.ceo.run(self.jobs)
        results["decisions"] = self._format_decisions()
        self._print_decisions()

        # STEP 4: Proposals
        print("\n" + "=" * 60)
        print("STEP 4 - PROPOSAL WRITER: Proposals")
        print("=" * 60)
        self.proposal_writer.run(self.jobs)
        results["proposals"] = self._format_proposals()
        self._print_proposals()

        if self.mode == Mode.REAL:
            playbook = self._generate_playbook()
            self._print_playbook(playbook)
            results.update(task_plans=[], delivery_qa=[], client_outcomes=playbook)
            return self._finish_report(results, [])

        print("\nSTEP 5 - CLIENT OUTCOMES")
        proposed = [job for job in self.jobs if job.decision.go]
        outcomes = {
            job.brief.id: self._select_outcome(job, index) for index, job in enumerate(proposed)
        }
        accepted = []
        for job in proposed:
            outcome = outcomes[job.brief.id]
            print(f"  {job.brief.id}: {outcome}")
            if outcome in ("WON_DIRECT", "WON_NEGOTIATED"):
                job.status = JobStatus.WON
                accepted.append(job)
            else:
                job.status = JobStatus.CLOSED

        print("\nSTEP 6 - MANAGER: Task Plans")
        self.manager.run(accepted)
        results["task_plans"] = self._format_task_plans()
        self._print_task_plans()

        print("\nSTEP 7 - DELIVERY + QA: Work & Review")
        results["delivery_qa"] = self._run_delivery_qa(accepted)
        results["client_outcomes"] = self._format_client_outcomes(outcomes)
        paid = [job for job in accepted if job.finance]
        return self._finish_report(results, paid)

    def _finish_report(self, results, completed_jobs):
        # STEP 8: Finance (use simulated finance if available, otherwise calculate)
        print("\n" + "=" * 60)
        print("STEP 8 - FINANCE AGENT: Final Accounting")
        print("=" * 60)
        finance_results = self._run_finance(completed_jobs)
        results["finance"] = finance_results
        self._print_finance_table(completed_jobs)

        # STEP 9: Director weekly report
        print("\n" + "=" * 60)
        print("STEP 9 - DIRECTOR: Weekly Report")
        print("=" * 60)
        weekly_report = self.director.run(completed_jobs, self.finance)
        results["weekly_report"] = self._format_weekly_report(weekly_report)
        self._print_weekly_report(weekly_report)

        # Next actions
        print("\n" + "=" * 60)
        print("NEXT ACTIONS FOR YOU")
        print("=" * 60)
        next_actions = self._get_next_actions()
        for i, action in enumerate(next_actions, 1):
            print(f"{i}. {action}")
        results["next_actions"] = next_actions

        return results

    def _run_delivery_qa(self, accepted: list[Job]) -> list[dict]:
        """Run delivery and QA for accepted jobs."""
        results = []
        for job in accepted:
            # Delivery
            delivery = self.delivery.run(job)

            # QA Review
            qa_result = self.qa.run(job)

            # Revision loop (max 2)
            revision_notes = []
            while not qa_result.passed and self.qa.can_revise(job):
                print(f"  → QA failed, revision {job.revision_count}/2")
                revision_notes.append(f"Revision {job.revision_count}: {qa_result.notes}")
                # In simulation, delivery agent "fixes" it
                delivery = self.delivery.run(job)  # Re-run delivery (simulated fix)
                qa_result = self.qa.run(job)

            results.append(
                {
                    "job_id": job.brief.id,
                    "title": job.brief.title[:50],
                    "delivery": delivery.content[:200] + "...",
                    "hours_spent": delivery.hours_spent,
                    "qa_passed": qa_result.passed,
                    "qa_notes": qa_result.notes,
                    "revisions": revision_notes,
                    "final_status": job.status.value,
                }
            )

            status = "✅ PASS" if qa_result.passed else "❌ FAIL (max revisions)"
            print(f"  {job.brief.id}: {status} | {delivery.hours_spent}hrs | {qa_result.notes}")

        return results

    def _select_outcome(self, job: Job, index: int) -> str:
        """Choose a simulated response before starting any work."""
        kind = job_kind(job.brief)
        if kind == "excel":
            return "WON_DIRECT"
        if kind == "landing":
            return "WON_NEGOTIATED"
        if kind == "blog":
            return ("NO_REPLY", "WON_NEGOTIATED")[index % 2]
        return ("WON_DIRECT", "WON_NEGOTIATED", "NO_REPLY")[index % 3]

    def _format_client_outcomes(self, outcomes: dict[str, str]) -> list[dict]:
        records = []
        for job in self.jobs:
            outcome = outcomes.get(job.brief.id, "NO-GO")
            reported = outcome
            if outcome == "NO_REPLY":
                record = self._simulate_no_reply(job)
            elif outcome == "NO-GO":
                reason = job.decision.reason if job.decision else "No decision recorded"
                record = {"reason": reason}
            elif job.qa_result and job.qa_result.passed:
                if outcome == "WON_DIRECT":
                    record = self._simulate_won_direct(job)
                else:
                    record = self._simulate_won_negotiated(job)
                job.status = JobStatus.PAID
            elif job.qa_result:
                # The client said yes but the work failed review: nothing is billable,
                # and the outcome must not read as a win.
                record = {
                    "summary": "Client accepted, but delivery did not pass QA; nothing billed."
                }
                if outcome in ("WON_DIRECT", "WON_NEGOTIATED"):
                    reported = "ACCEPTED_QA_FAILED"
            else:
                record = {"summary": "Proposal was not accepted."}
            records.append({**record, "job_id": job.brief.id, "outcome": reported})
        return records

    def _simulate_won_direct(self, job: Job) -> dict:
        """Simulate client accepts proposal directly."""
        # Update job with final price
        final_budget = job.brief.budget
        job.finance = self.finance.run(job)

        return {
            "job_id": job.brief.id,
            "outcome": "WON_DIRECT",
            "summary": f"Client accepted ${final_budget:.0f}. Delivered in {job.delivery.hours_spent}hrs. Paid in full.",
            "client_messages": [
                {
                    "from_client": True,
                    "content": "Sounds good. File attached. Need it by Friday EOD. Let me know if anything's unclear.",
                },
                {
                    "from_client": False,
                    "content": "Got it, thanks. I'll start now and deliver by Friday EOD. Two quick confirmations: (1) Should I delete rows with missing emails or move them to a separate sheet? (2) Any specific date format you prefer, or is ISO (YYYY-MM-DD) fine?",
                },
                {
                    "from_client": True,
                    "content": "Move missing emails to separate sheet. ISO format is perfect.",
                },
                {
                    "from_client": True,
                    "content": "Looks perfect. Clean file is exactly what I needed. Releasing payment now. Thanks!",
                },
                {
                    "from_client": False,
                    "content": "Great to hear! Payment received — thank you. If you need any other sheets cleaned or want a macro/template for future files, just let me know. Would appreciate a quick review on the platform if you have a moment.",
                },
            ],
            "final_rate": job.finance.effective_rate,
            "verdict": job.finance.verdict,
        }

    def _simulate_won_negotiated(self, job: Job) -> dict:
        """Simulate client negotiates price down."""
        original_budget = job.brief.budget
        # Client asks for 15-20% discount, but not below min rate
        min_acceptable = self.profile.min_hourly_rate * job.delivery.hours_spent * 1.1
        negotiated_price = max(min_acceptable, original_budget * 0.85)

        job.finance = FinanceEntry(
            job_id=job.brief.id,
            budget=negotiated_price,
            hours_logged=job.delivery.hours_spent,
            effective_rate=negotiated_price / max(job.delivery.hours_spent, 0.25),
            profit=negotiated_price,
            verdict=(
                "WORTH IT"
                if (negotiated_price / max(job.delivery.hours_spent, 0.25))
                >= self.profile.min_hourly_rate
                else "NOT WORTH IT"
            ),
        )

        # Customize message based on job type
        kind = job_kind(job.brief)
        if kind == "landing":
            scope_msg = "single static page (HTML/CSS/JS), your copy/images, contact form via Formspree, 2 tweak rounds, deployed to Netlify. No CMS, no animations, no extra pages."
            revision_msg = "Looks great. One tweak: can the header background be a soft cream instead of white?"
        elif kind == "excel":
            scope_msg = "clean the sheet as specified: remove duplicates, standardize dates/formats, flag missing data. No formula rebuilding, no pivot tables, no charts."
            revision_msg = "One tweak: can you also highlight the flagged rows in yellow?"
        else:
            scope_msg = "the agreed scope with 1 revision round."
            revision_msg = "One tweak: can you adjust the tone slightly?"

        return {
            "job_id": job.brief.id,
            "outcome": "WON_NEGOTIATED",
            "summary": f"Client negotiated ${negotiated_price:.0f} (from ${original_budget:.0f}). Delivered with 1 revision. Paid.",
            "client_messages": [
                {
                    "from_client": True,
                    "content": f"I like your approach. Budget is tight at ${negotiated_price:.0f} — can you do it for that? I have all materials ready.",
                },
                {
                    "from_client": False,
                    "content": f"I can do ${negotiated_price:.0f} if scope stays exactly as proposed: {scope_msg} Does that work?",
                },
                {"from_client": True, "content": "Yes, that works. Files attached. Let's go."},
                {"from_client": True, "content": revision_msg},
                {
                    "from_client": False,
                    "content": "Done — updated deliverable: [link]. Let me know if anything else.",
                },
                {"from_client": True, "content": "Perfect. Approving now."},
                {
                    "from_client": False,
                    "content": "Thanks! Final files attached. Payment released — appreciated. Quick review would help. Happy to work together again.",
                },
            ],
            "final_rate": job.finance.effective_rate,
            "verdict": job.finance.verdict,
        }

    def _simulate_no_reply(self, job: Job) -> dict:
        """Simulate client never replies."""
        return {
            "job_id": job.brief.id,
            "outcome": "NO_REPLY",
            "summary": "No response after proposal + 2 follow-ups. Lead closed.",
            "client_messages": [
                {"from_client": False, "content": PLAYBOOK_MESSAGES["B_no_reply_48h"]},
                {"from_client": False, "content": PLAYBOOK_MESSAGES["B_no_reply_5d"]},
            ],
            "director_note": "No reply after 2 follow-ups = close lead. Proposal was specific; likely budget mismatch. Next time, don't counter — just pass or state rate upfront.",
        }

    def _generate_playbook(self) -> dict[str, Any]:
        """Generate the complete playbook for real mode."""
        playbook = {}
        for job in self.jobs:
            if not job.decision or not job.decision.go:
                continue
            playbook[job.brief.id] = {
                "job_title": job.brief.title,
                "scenarios": dict(PLAYBOOK_MESSAGES.items()),
            }
        return playbook

    def _run_finance(self, jobs: list[Job]) -> dict:
        """Run finance tracking for all jobs."""
        results = []
        for job in jobs:
            if job.decision and job.decision.go and job.delivery:
                if not job.finance:
                    entry = self.finance.run(job)
                else:
                    entry = job.finance
                if not self.finance.is_billable(job):
                    continue
                results.append(
                    {
                        "job_id": job.brief.id,
                        "title": job.brief.title[:40],
                        "budget": entry.budget,
                        "hours": entry.hours_logged,
                        "effective_rate": round(entry.effective_rate, 2),
                        "profit": entry.profit,
                        "verdict": entry.verdict,
                    }
                )

        summary = self.finance.weekly_summary(jobs)
        return {
            "per_job": results,
            "weekly_total": {
                "hours": summary["total_hours"],
                "income": summary["total_income"],
                "avg_rate": round(summary["avg_rate"], 2),
                "jobs_completed": summary["jobs"],
            },
        }

    # Formatting methods for output
    def _format_scores(self) -> list[dict]:
        return [
            {
                "job_id": job.brief.id,
                "title": job.brief.title[:40],
                "fit": job.score.fit,
                "pay": job.score.pay,
                "risk": job.score.risk,
                "est_hours": job.score.est_hours,
                "effective_rate": round(job.score.effective_rate, 2),
                "flags": job.score.flags,
                "scam_risk": job.score.is_scam_risk,
            }
            for job in self.jobs
            if job.score
        ]

    def _format_decisions(self) -> list[dict]:
        return [
            {
                "job_id": job.brief.id,
                "go": job.decision.go,
                "reason": job.decision.reason,
                "suggested_price": job.decision.suggested_price,
            }
            for job in self.jobs
            if job.decision
        ]

    def _format_proposals(self) -> list[dict]:
        return [
            {
                "job_id": job.brief.id,
                "content": job.proposal.content,
                "questions": job.proposal.clarifying_questions,
                "word_count": job.proposal.word_count,
            }
            for job in self.jobs
            if job.proposal
        ]

    def _format_task_plans(self) -> list[dict]:
        return [
            {
                "job_id": job.brief.id,
                "tasks": [
                    {
                        "id": t.id,
                        "description": t.description,
                        "est_hours": t.est_hours,
                        "deadline": t.deadline.isoformat(),
                    }
                    for t in job.tasks
                ],
            }
            for job in self.jobs
            if job.tasks
        ]

    def _format_weekly_report(self, report: WeeklyReport) -> dict:
        return {
            "jobs_completed": report.jobs_completed,
            "total_hours": report.total_hours,
            "total_income": report.total_income,
            "avg_effective_rate": round(report.avg_effective_rate, 2),
            "what_worked": report.what_worked,
            "what_failed": report.what_failed,
            "changes_next_week": report.changes_next_week,
            "proposals_to_send": report.proposals_to_send,
            "monthly_projection": report.monthly_projection,
        }

    def _print_playbook(self, playbook: dict[str, Any]):
        """Print the playbook for real mode."""
        print("\n📋 PLAYBOOK - Copy-paste ready messages for every client scenario:\n")
        for job_id, data in playbook.items():
            print(f"--- {job_id}: {data['job_title']} ---")
            for scenario, message in data["scenarios"].items():
                print(f"\n  [{scenario}]")
                print(f"  {message}")
            print()

    def _get_next_actions(self) -> list[str]:
        if self.mode == Mode.FULL_SIMULATION:
            return [
                "Review the simulated client outcomes and earnings",
                "Use proposals as templates for real job applications",
                "Track actual hours vs estimates to calibrate rates",
                "Send 8-10 proposals next week targeting Excel + landing pages",
                "Raise landing page minimum to $100 for better margins",
            ]
        else:
            return [
                "Send the proposals to clients on your platform",
                "When clients reply, use the playbook messages (copy-paste ready)",
                "Start work only after: file received + scope confirmed + milestone funded",
                "Track hours in a simple spreadsheet (job, date, task, hours)",
                "After each job closes: log actual hours, final pay, client rating, one lesson",
            ]

    # Print methods
    def _print_scores_table(self):
        print(
            f"{'ID':<10} {'Title':<30} {'Fit':>3} {'Pay':>3} {'Risk':>4} {'EstHrs':>6} {'EffRate':>8} {'Flags'}"
        )
        print("-" * 90)
        for job in self.jobs:
            if not job.score:
                continue
            s = job.score
            flags = "; ".join(s.flags) if s.flags else "—"
            scam = " 🚨 SCAM" if s.is_scam_risk else ""
            print(
                f"{job.brief.id:<10} {job.brief.title[:30]:<30} {s.fit:>3} {s.pay:>3} {s.risk:>4} {s.est_hours:>6.1f} ${s.effective_rate:>7.1f} {flags}{scam}"
            )

    def _print_decisions(self):
        for job in self.jobs:
            if not job.decision:
                continue
            d = job.decision
            status = "✅ GO" if d.go else "❌ NO-GO"
            price_info = f" (suggest: ${d.suggested_price:.0f})" if d.suggested_price else ""
            print(f"  {job.brief.id}: {status} — {d.reason}{price_info}")

    def _print_proposals(self):
        for job in self.jobs:
            if not job.proposal:
                continue
            p = job.proposal
            print(f"\n  --- {job.brief.id} ({p.word_count} words) ---")
            print(f"  {p.content[:150]}...")
            print(f"  Questions: {p.clarifying_questions}")

    def _print_task_plans(self):
        for job in self.jobs:
            if not job.tasks:
                continue
            print(
                f"\n  {job.brief.id} — {len(job.tasks)} tasks, {sum(t.est_hours for t in job.tasks):.1f}hrs total:"
            )
            for t in job.tasks:
                print(
                    f"    {t.id}: {t.description} ({t.est_hours}h) — due {t.deadline.strftime('%m/%d %H:%M')}"
                )

    def _print_finance_table(self, jobs: list[Job]):
        print(
            f"{'Job ID':<12} {'Title':<30} {'Budget':>8} {'Hours':>6} {'Rate/hr':>9} {'Profit':>8} {'Verdict'}"
        )
        print("-" * 85)
        for job in jobs:
            if not job.finance:
                continue
            f = job.finance
            print(
                f"{job.brief.id:<12} {job.brief.title[:30]:<30} ${f.budget:>7.0f} {f.hours_logged:>6.1f} ${f.effective_rate:>8.1f} ${f.profit:>7.0f} {f.verdict}"
            )

        summary = self.finance.weekly_summary(jobs)
        if summary["jobs"] > 0:
            print("-" * 85)
            print(
                f"{'WEEK TOTAL':<42} {summary['total_hours']:>6.1f} ${summary['avg_rate']:>8.1f} ${summary['total_income']:>7.0f}"
            )

    def _print_weekly_report(self, report: WeeklyReport):
        print(f"Jobs Completed: {report.jobs_completed}")
        print(f"Total Hours: {report.total_hours:.1f}")
        print(f"Total Income: ${report.total_income:.0f}")
        print(f"Avg Effective Rate: ${report.avg_effective_rate:.1f}/hr")
        print("\n✅ What Worked:")
        for w in report.what_worked:
            print(f"  • {w}")
        print("\n❌ What Failed:")
        for f in report.what_failed:
            print(f"  • {f}")
        print("\n🔧 Changes Next Week:")
        for c in report.changes_next_week:
            print(f"  • {c}")
        print(f"\n📈 Proposals to Send Next Week: {report.proposals_to_send}")
        print(f"💰 Monthly Projection: ${report.monthly_projection:.0f}")


def create_default_profile() -> Profile:
    """Create the default user profile."""
    return Profile(
        skills=["Python", "basic web development", "content writing", "data entry", "Excel"],
        services=["blog writing", "Excel data cleaning", "simple landing pages"],
        hours_per_week=15,
        min_hourly_rate=8.0,
        tone="simple, clear, professional English",
    )


def run_simulation(job_briefs: list[str], profile: Optional[Profile] = None) -> dict[str, Any]:
    """Run the full simulation with given job briefs."""
    if profile is None:
        profile = create_default_profile()

    agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
    agency.add_job_briefs(job_briefs)
    return agency.run_full_workflow()


def run_real_mode(job_briefs: list[str], profile: Optional[Profile] = None) -> dict[str, Any]:
    """Run in real mode (up to proposals + playbook)."""
    if profile is None:
        profile = create_default_profile()

    agency = FreelancerAgency(profile, Mode.REAL)
    agency.add_job_briefs(job_briefs)
    return agency.run_full_workflow()
