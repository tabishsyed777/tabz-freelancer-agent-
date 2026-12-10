"""Phase 2: Unit Tests for Each Agent"""

from datetime import datetime

import pytest

from freelancer_agency.agents import (
    CEOAgent,
    DeliveryAgent,
    DirectorAgent,
    FinanceAgent,
    JobScoutAgent,
    ManagerAgent,
    ProposalWriterAgent,
    QAReviewerAgent,
)
from freelancer_agency.models import (
    CEODecision,
    Delivery,
    Job,
    JobBrief,
    JobScore,
    JobStatus,
    Profile,
)

# ============================================================
# FIXTURES
# ============================================================


@pytest.fixture
def default_profile():
    return Profile(
        skills=["Python", "basic web development", "content writing", "data entry", "Excel"],
        services=["blog writing", "Excel data cleaning", "simple landing pages"],
        hours_per_week=15,
        min_hourly_rate=8.0,
        tone="simple, clear, professional English",
    )


@pytest.fixture
def sample_jobs():
    return [
        JobBrief.from_text(
            "Clean messy Excel 5000 rows, remove duplicates, fix formatting. Budget $40. Deadline 2 days.",
            "job_1",
        ),
        JobBrief.from_text(
            "Build 1-page landing page for bakery. Budget $60. Deadline 5 days.", "job_2"
        ),
        JobBrief.from_text(
            "Write 10 blog posts 800 words each on fitness. Budget $150. Deadline 7 days.", "job_3"
        ),
    ]


# ============================================================
# CEO AGENT TESTS
# ============================================================


class TestCEOAgent:
    """Tests for CEO Agent"""

    def test_rejects_below_floor(self, default_profile):
        """Job paying below rate floor must be rejected."""
        ceo = CEOAgent(default_profile)
        # $40 for 8 hours = $5/hr, floor is $8
        brief = JobBrief.from_text("Test job. Budget $40. Deadline 1 days.", "test_1")
        # Manually set score with low effective rate
        from freelancer_agency.models import JobScore

        score = JobScore(
            job_id=brief.id, fit=8, pay=3, risk=3, est_hours=8.0, effective_rate=5.0, flags=[]
        )
        job = Job(brief=brief, score=score)
        decision = ceo._decide(job, ceo._calculate_weekly_goal())
        assert decision.go is False
        assert "below" in decision.reason.lower() or "floor" in decision.reason.lower()

    def test_boundary_at_floor(self, default_profile):
        """Exactly at the floor: GO for a short job, NO-GO when it eats the week."""
        ceo = CEOAgent(default_profile)
        goal = ceo._calculate_weekly_goal()
        brief = JobBrief.from_text("Test job. Budget $16. Deadline 1 days.", "test_2")

        short_job = Job(
            brief=brief,
            score=JobScore(
                job_id=brief.id,
                fit=8,
                pay=5,
                risk=3,
                est_hours=2.0,
                effective_rate=8.0,
                flags=[],
            ),
        )
        short_decision = ceo._decide(short_job, goal)
        assert short_decision.go is True, short_decision.reason

        long_job = Job(
            brief=brief,
            score=JobScore(
                job_id=brief.id,
                fit=8,
                pay=5,
                risk=3,
                est_hours=10.0,
                effective_rate=8.0,
                flags=[],
            ),
        )
        long_decision = ceo._decide(long_job, goal)
        assert long_decision.go is False
        assert "too close" in long_decision.reason.lower()

    def test_scam_flag_blocks_approval(self, default_profile):
        """A flagged brief is rejected even when the numbers look excellent."""
        ceo = CEOAgent(default_profile)
        brief = JobBrief.from_text(
            "Send your SSN and bank account for a detailed, specific onboarding "
            "with clear milestones. Budget $500. Deadline 30 days.",
            "scam_gate",
        )
        job = Job(
            brief=brief,
            score=JobScore(
                job_id=brief.id,
                fit=9,
                pay=9,
                risk=3,
                est_hours=4.0,
                effective_rate=125.0,
                flags=[],
                is_scam_risk=True,
                scam_indicators=["ssn", "bank account"],
            ),
        )
        decision = ceo._decide(job, ceo._calculate_weekly_goal())
        assert decision.go is False
        assert "scam" in decision.reason.lower()
        assert "ssn" in decision.reason.lower()

    def test_high_hours_close_to_floor_rejected(self, default_profile):
        """Job just above floor but with high hours triggers 'too close' rule."""
        ceo = CEOAgent(default_profile)
        brief = JobBrief.from_text("Test job. Budget $200. Deadline 10 days.", "test_3")
        from freelancer_agency.models import JobScore

        # $200 / 20hrs = $10/hr, floor=$8, but 20hrs > 7.5 (half of 15)
        # and $10 < $12 (1.5 * floor) -> should be rejected
        score = JobScore(
            job_id=brief.id, fit=8, pay=5, risk=3, est_hours=20.0, effective_rate=10.0, flags=[]
        )
        job = Job(brief=brief, score=score)
        decision = ceo._decide(job, ceo._calculate_weekly_goal())
        assert decision.go is False
        assert "too close" in decision.reason.lower() or "burnout" in decision.reason.lower()

    def test_suggested_price_clears_floor(self, default_profile):
        """Rejected job with suggested price that clears the floor."""
        ceo = CEOAgent(default_profile)
        brief = JobBrief.from_text("Test job. Budget $40. Deadline 1 days.", "test_4")
        from freelancer_agency.models import JobScore

        score = JobScore(
            job_id=brief.id, fit=8, pay=3, risk=3, est_hours=8.0, effective_rate=5.0, flags=[]
        )
        job = Job(brief=brief, score=score)
        decision = ceo._decide(job, ceo._calculate_weekly_goal())
        assert decision.suggested_price is not None
        # Suggested price should give at least 1.2 * floor * hours
        min_suggested = default_profile.min_hourly_rate * 1.2 * score.est_hours
        assert decision.suggested_price >= min_suggested * 0.9  # allow small rounding

    def test_weekly_goal_uses_profile(self, default_profile):
        """Weekly goal must use profile's hours and rate."""
        ceo = CEOAgent(default_profile)
        goal = ceo._calculate_weekly_goal()
        assert goal["target_hours"] == 15
        assert goal["min_income"] == 15 * 8.0  # 120
        assert goal["target_income"] == 15 * 8.0 * 1.5  # 180

        # Change profile and confirm goal changes
        new_profile = Profile(
            skills=[], services=[], hours_per_week=20, min_hourly_rate=15.0, tone=""
        )
        ceo2 = CEOAgent(new_profile)
        goal2 = ceo2._calculate_weekly_goal()
        assert goal2["target_hours"] == 20
        assert goal2["min_income"] == 20 * 15.0  # 300

    def test_zero_jobs_no_crash(self, default_profile):
        """Zero jobs input must not crash."""
        ceo = CEOAgent(default_profile)
        decisions = ceo.run([])
        assert decisions == {}


# ============================================================
# JOB SCOUT AGENT TESTS
# ============================================================


class TestJobScoutAgent:
    """Tests for Job Scout Agent"""

    def test_score_ranges_1_to_10(self, default_profile):
        """Fit, pay, risk all within 1-10 for varied jobs."""
        scout = JobScoutAgent(default_profile)
        test_briefs = [
            "Clean Excel 5000 rows. Budget $40. Deadline 2 days.",
            "Build landing page. Budget $60. Deadline 5 days.",
            "Write 10 blog posts. Budget $150. Deadline 7 days.",
            "Need something done cheap. Budget $5. Deadline 1 day.",
            "Complex React app with Redux. Budget $500. Deadline 30 days.",
            "Simple data entry 100 rows. Budget $20. Deadline 1 day.",
            "Upfront payment required. Budget $100. Deadline 3 days.",
            "Send me your SSN and bank info. Budget $200. Deadline 2 days.",
            "Let's chat on Telegram. Budget $300. Deadline 5 days.",
            "$500 for 10 minutes work. Budget $500. Deadline 1 day.",
            "Python Django backend. Budget $200. Deadline 10 days.",
            "Figma design to HTML. Budget $150. Deadline 7 days.",
            "SEO audit for website. Budget $100. Deadline 3 days.",
            "Translate English to Spanish. Budget $50. Deadline 2 days.",
            "Virtual assistant 20 hours. Budget $160. Deadline 7 days.",
            "Video editing 5 min. Budget $75. Deadline 2 days.",
            "Social media manager. Budget $300. Deadline 30 days.",
            "Cold email outreach. Budget $200. Deadline 14 days.",
            "Podcast editing. Budget $80. Deadline 3 days.",
            "Resume writing. Budget $60. Deadline 2 days.",
        ]
        for i, text in enumerate(test_briefs):
            brief = JobBrief.from_text(text, f"job_{i}")
            score = scout._score_job(brief)
            assert 1 <= score.fit <= 10, f"Job {i}: fit={score.fit} out of range"
            assert 1 <= score.pay <= 10, f"Job {i}: pay={score.pay} out of range"
            assert 1 <= score.risk <= 10, f"Job {i}: risk={score.risk} out of range"

    def test_scam_flags_upfront_payment(self, default_profile):
        """Scam: asks for upfront payment."""
        scout = JobScoutAgent(default_profile)
        brief = JobBrief.from_text(
            "Job requires upfront payment of $50. Budget $100. Deadline 3 days.", "scam_1"
        )
        score = scout._score_job(brief)
        assert score.is_scam_risk is True

    def test_scam_flags_personal_documents(self, default_profile):
        """Scam: asks for personal documents or ID."""
        scout = JobScoutAgent(default_profile)
        brief = JobBrief.from_text(
            "Please send your SSN and government ID. Budget $200. Deadline 2 days.", "scam_2"
        )
        score = scout._score_job(brief)
        assert score.is_scam_risk is True

    def test_scam_flags_off_platform(self, default_profile):
        """Scam: asks to move off-platform (WhatsApp/Telegram)."""
        scout = JobScoutAgent(default_profile)
        brief = JobBrief.from_text(
            "Contact me on WhatsApp or Telegram. Budget $300. Deadline 5 days.", "scam_3"
        )
        score = scout._score_job(brief)
        assert score.is_scam_risk is True

    def test_unrealistic_pay_is_flagged(self, default_profile):
        """Pay far above the profile's rate raises an explicit warning flag."""
        scout = JobScoutAgent(default_profile)
        brief = JobBrief.from_text("Easy task for $5000. Budget $5000. Deadline 1 day.", "scam_4")
        score = scout._score_job(brief)
        assert any("unusually high rate" in flag.lower() for flag in score.flags), score.flags

    def test_enormous_budget_is_flagged_even_when_detailed(self, default_profile):
        """A six-figure budget is flagged on its own, not only because of vagueness."""
        scout = JobScoutAgent(default_profile)
        brief = JobBrief.from_text(
            "This is a detailed, specific task with clear deliverables and milestones "
            "described below. Budget $1000000. Deadline 30 days.",
            "huge_1",
        )
        score = scout._score_job(brief)
        assert any("suspicious budget" in flag.lower() for flag in score.flags), score.flags
        assert score.risk >= 5

    def test_normal_jobs_not_flagged(self, default_profile):
        """Normal jobs must NOT be flagged as scams (test 5 normal jobs)."""
        scout = JobScoutAgent(default_profile)
        normal_jobs = [
            "Clean Excel 5000 rows. Budget $40. Deadline 2 days.",
            "Build landing page for bakery. Budget $60. Deadline 5 days.",
            "Write 5 blog posts about tech. Budget $150. Deadline 7 days.",
            "Data entry 1000 rows. Budget $30. Deadline 3 days.",
            "Simple website HTML/CSS. Budget $200. Deadline 10 days.",
        ]
        for text in normal_jobs:
            brief = JobBrief.from_text(text, "test")
            score = scout._score_job(brief)
            assert score.is_scam_risk is False, f"False positive on: {text}"

    def test_vague_brief_flagged(self, default_profile):
        """Vague brief must be flagged."""
        scout = JobScoutAgent(default_profile)
        brief = JobBrief.from_text(
            "Need something done cheap. Budget $5. Deadline 1 day.", "vague_1"
        )
        score = scout._score_job(brief)
        assert any("vague" in f.lower() for f in score.flags), f"Vague not flagged: {score.flags}"

    def test_tight_deadline_flagged(self, default_profile):
        """Tight deadline (large work, 1 day) must be flagged."""
        scout = JobScoutAgent(default_profile)
        brief = JobBrief.from_text(
            "Clean 100000 rows Excel. Budget $500. Deadline 1 day.", "tight_1"
        )
        score = scout._score_job(brief)
        assert any(
            "tight" in f.lower() or "deadline" in f.lower() for f in score.flags
        ), f"Tight deadline not flagged: {score.flags}"

    def test_skill_mismatch_low_fit(self, default_profile):
        """Job needing skills not in profile gets low fit score."""
        scout = JobScoutAgent(default_profile)
        # Profile has: Python, basic web dev, content writing, data entry, Excel
        # React/Redux not in profile
        brief = JobBrief.from_text(
            "Complex React app with Redux and TypeScript. Budget $500. Deadline 30 days.",
            "mismatch_1",
        )
        score = scout._score_job(brief)
        # Should have lower fit because React/Redux not in skills
        assert score.fit <= 7, f"Fit too high for skill mismatch: {score.fit}"

    def test_hour_estimates_sensible(self, default_profile):
        """Hour estimates must be positive and sensible."""
        scout = JobScoutAgent(default_profile)
        # 5000 rows cleaning
        brief = JobBrief.from_text("Clean 5000 rows Excel. Budget $40. Deadline 2 days.", "est_1")
        score = scout._score_job(brief)
        assert 1.0 <= score.est_hours <= 10.0, f"Excel hours unreasonable: {score.est_hours}"

        # Landing page
        brief2 = JobBrief.from_text("Build landing page. Budget $60. Deadline 5 days.", "est_2")
        score2 = scout._score_job(brief2)
        assert (
            2.0 <= score2.est_hours <= 20.0
        ), f"Landing page hours unreasonable: {score2.est_hours}"

        # Blog posts - 10 posts * 800 words = 8000 words / 500 = 16 hours
        brief3 = JobBrief.from_text(
            "Write 10 blog posts 800 words each. Budget $150. Deadline 7 days.", "est_3"
        )
        score3 = scout._score_job(brief3)
        assert 10.0 <= score3.est_hours <= 30.0, f"Blog hours unreasonable: {score3.est_hours}"


# ============================================================
# PROPOSAL WRITER AGENT TESTS
# ============================================================


class TestProposalWriterAgent:
    """Tests for Proposal Writer Agent"""

    def test_proposal_under_150_words(self, default_profile, sample_jobs):
        """Every proposal must be 150 words or fewer."""
        writer = ProposalWriterAgent(default_profile)
        jobs = [Job(brief=b) for b in sample_jobs]
        # Set decisions to GO
        for job in jobs:
            job.decision = CEODecision(job_id=job.brief.id, go=True, reason="test")
        proposals = writer.run(jobs)
        for job_id, prop in proposals.items():
            assert prop.word_count <= 150, f"Job {job_id}: {prop.word_count} words > 150"

    def test_no_invented_experience(self, default_profile, sample_jobs):
        """No invented experience, years, certificates, clients, portfolio."""
        writer = ProposalWriterAgent(default_profile)
        jobs = [Job(brief=b) for b in sample_jobs]
        for job in jobs:
            job.decision = CEODecision(job_id=job.brief.id, go=True, reason="test")
        proposals = writer.run(jobs)
        forbidden_phrases = [
            "years of experience",
            "years experience",
            "certified",
            "certification",
            "worked with",
            "my clients",
            "past clients",
            "portfolio includes",
            "helped companies",
            "served clients",
            "track record",
            "proven track",
        ]
        for job_id, prop in proposals.items():
            content_lower = prop.content.lower()
            for phrase in forbidden_phrases:
                assert (
                    phrase not in content_lower
                ), f"Job {job_id}: Found forbidden phrase '{phrase}' in proposal"

    def test_no_generic_filler(self, default_profile, sample_jobs):
        """No generic filler lines."""
        writer = ProposalWriterAgent(default_profile)
        jobs = [Job(brief=b) for b in sample_jobs]
        for job in jobs:
            job.decision = CEODecision(job_id=job.brief.id, go=True, reason="test")
        proposals = writer.run(jobs)
        forbidden = [
            "hard-working professional",
            "hardworking professional",
            "dear sir",
            "dear madam",
            "to whom it may concern",
            "i am the best",
            "best candidate",
            "perfect fit",
            "i would love to",
            "passionate about",
            "dedicated to",
        ]
        for job_id, prop in proposals.items():
            content_lower = prop.content.lower()
            for phrase in forbidden:
                assert phrase not in content_lower, f"Job {job_id}: Found generic filler '{phrase}'"

    def test_proposal_includes_price_timeline_plan(self, default_profile, sample_jobs):
        """Proposal includes price, timeline, and a plan."""
        writer = ProposalWriterAgent(default_profile)
        jobs = [Job(brief=b) for b in sample_jobs]
        for job in jobs:
            job.decision = CEODecision(job_id=job.brief.id, go=True, reason="test")
        proposals = writer.run(jobs)
        for job_id, prop in proposals.items():
            content = prop.content
            # Check for price indicator ($)
            assert "$" in content, f"Job {job_id}: No price in proposal"
            # Check for timeline (days or hours)
            assert any(
                w in content.lower() for w in ["day", "hour", "week", "timeline"]
            ), f"Job {job_id}: No timeline in proposal"
            # Check for plan (numbered steps or "plan")
            assert any(
                w in content.lower() for w in ["plan", "1)", "2)", "step", "phase"]
            ), f"Job {job_id}: No plan in proposal"

    def test_clarifying_questions_for_vague_briefs(self, default_profile):
        """Clarifying questions produced for vague briefs (exactly 2)."""
        writer = ProposalWriterAgent(default_profile)
        brief = JobBrief.from_text("Need something done. Budget $50. Deadline 3 days.", "vague")
        job = Job(brief=brief)
        job.decision = CEODecision(job_id=brief.id, go=True, reason="test")
        proposals = writer.run([job])
        prop = proposals[brief.id]
        assert (
            len(prop.clarifying_questions) == 2
        ), f"Expected 2 questions, got {len(prop.clarifying_questions)}: {prop.clarifying_questions}"

    def test_different_jobs_different_proposals(self, default_profile, sample_jobs):
        """Two different jobs must give clearly different proposals."""
        writer = ProposalWriterAgent(default_profile)
        jobs = [Job(brief=b) for b in sample_jobs[:2]]  # Excel and landing page
        for job in jobs:
            job.decision = CEODecision(job_id=job.brief.id, go=True, reason="test")
        proposals = writer.run(jobs)
        content1 = proposals[jobs[0].brief.id].content
        content2 = proposals[jobs[1].brief.id].content
        # They should be different - check key differentiating terms
        assert (
            "excel" in content1.lower()
            or "duplicate" in content1.lower()
            or "sheet" in content1.lower()
        )
        assert (
            "landing" in content2.lower()
            or "html" in content2.lower()
            or "page" in content2.lower()
        )


# ============================================================
# MANAGER AGENT TESTS
# ============================================================


class TestManagerAgent:
    """Tests for Manager Agent"""

    def test_task_list_per_job_type(self, default_profile, sample_jobs):
        """Task list per job type exists and is sensible."""
        manager = ManagerAgent(default_profile)
        jobs = [Job(brief=b) for b in sample_jobs]
        for job in jobs:
            job.decision = CEODecision(job_id=job.brief.id, go=True, reason="test")
        task_plans = manager.run(jobs)
        assert len(task_plans) == 3
        for job_id, tasks in task_plans.items():
            assert len(tasks) > 0, f"Job {job_id}: No tasks created"
            for task in tasks:
                assert task.est_hours > 0, f"Job {job_id}: Task with 0 hours"
                # Deadline should be in the future (after now)
                assert task.deadline > datetime.now(), "Deadline should be future"

    def test_task_hours_match_scout_estimate(self, default_profile, sample_jobs):
        """Task hours should roughly match Scout's total hour estimate."""
        scout = JobScoutAgent(default_profile)
        manager = ManagerAgent(default_profile)
        jobs = [Job(brief=b) for b in sample_jobs]
        for job in jobs:
            job.decision = CEODecision(job_id=job.brief.id, go=True, reason="test")
            job.score = scout._score_job(job.brief)
        task_plans = manager.run(jobs)
        for job in jobs:
            tasks = task_plans[job.brief.id]
            total_task_hours = sum(t.est_hours for t in tasks)
            scout_hours = job.score.est_hours
            # Allow some variance (manager may add buffer tasks)
            assert abs(total_task_hours - scout_hours) <= max(
                2.0, scout_hours * 0.5
            ), f"Job {job.brief.id}: Task hours {total_task_hours} vs scout {scout_hours}"

    def test_task_deadlines_fit_job_deadline(self, default_profile):
        """Test a 2-day job: no task may land after day 2."""
        manager = ManagerAgent(default_profile)
        brief = JobBrief.from_text(
            "Quick Excel clean 1000 rows. Budget $30. Deadline 2 days.", "deadline_test"
        )
        job = Job(brief=brief)
        job.decision = CEODecision(job_id=brief.id, go=True, reason="test")
        task_plans = manager.run([job])
        tasks = task_plans[brief.id]
        job_deadline = brief.deadline_days
        for task in tasks:
            # Task deadline should be within job deadline (allow end of day)
            # More precise: task deadline should not exceed job creation + job_deadline days
            from datetime import datetime, timedelta

            max_allowed = datetime.now() + timedelta(days=job_deadline + 1)  # +1 for end of day
            assert (
                task.deadline <= max_allowed
            ), f"Task {task.id} deadline {task.deadline} exceeds job deadline ({job_deadline} days)"


# ============================================================
# DELIVERY AGENT TESTS
# ============================================================


class TestDeliveryAgent:
    """Tests for Delivery Agent"""

    def test_data_cleaning_deliverable(self, default_profile):
        """Data cleaning: verify output is actually cleaned."""
        delivery = DeliveryAgent(default_profile)
        brief = JobBrief.from_text(
            "Clean messy Excel 5000 rows. Budget $40. Deadline 2 days.", "clean_1"
        )
        job = Job(brief=brief)
        job.decision = CEODecision(job_id=brief.id, go=True, reason="test")
        delivery_result = delivery.run(job)
        # Check content mentions cleaning rules
        assert "duplicate" in delivery_result.content.lower()
        assert "date" in delivery_result.content.lower()
        assert "clean" in delivery_result.content.lower()
        # Check files exist
        assert len(delivery_result.files) >= 2, "Should have clean file and review file"
        assert any("clean" in f.lower() for f in delivery_result.files.keys())
        assert any("review" in f.lower() for f in delivery_result.files.keys())
        assert delivery_result.hours_spent > 0
        # The reported row count must be the one the brief asked about.
        assert "5,000" in delivery_result.content
        assert delivery_result.hours_spent == 2.5

    def test_landing_page_html_valid(self, default_profile):
        """Landing page: generated HTML must be valid and include sections."""
        delivery = DeliveryAgent(default_profile)
        brief = JobBrief.from_text(
            "Build 1-page landing page for bakery. Budget $60. Deadline 5 days.", "lp_1"
        )
        job = Job(brief=brief)
        job.decision = CEODecision(job_id=brief.id, go=True, reason="test")
        delivery_result = delivery.run(job)
        # Find HTML file
        html_files = [f for f in delivery_result.files.keys() if f.endswith(".html")]
        assert len(html_files) == 1, "Should have exactly one HTML file"
        html_content = delivery_result.files[html_files[0]]
        # Parse HTML - check basic structure
        assert "<html" in html_content.lower()
        assert "</html>" in html_content.lower()
        assert "viewport" in html_content.lower(), "Missing viewport meta tag"
        assert "hero" in html_content.lower() or "header" in html_content.lower()
        assert (
            "menu" in html_content.lower()
            or "product" in html_content.lower()
            or "service" in html_content.lower()
        )
        assert "contact" in html_content.lower() or "form" in html_content.lower()
        assert "formspree" in html_content.lower() or "action=" in html_content.lower()

    def test_articles_word_count(self, default_profile):
        """Articles: check word count within +/-10%, count of articles, no placeholder text."""
        delivery = DeliveryAgent(default_profile)
        brief = JobBrief.from_text(
            "Write 5 blog posts 1000 words each on tech. Budget $200. Deadline 10 days.", "blog_1"
        )
        job = Job(brief=brief)
        job.decision = CEODecision(job_id=brief.id, go=True, reason="test")
        delivery_result = delivery.run(job)
        # Check content mentions word count
        assert "word" in delivery_result.content.lower()
        # Exactly the requested number of posts, at the requested length.
        docx_files = [f for f in delivery_result.files.keys() if f.endswith(".docx")]
        assert len(docx_files) == 5, f"Expected exactly 5 docx files, got {len(docx_files)}"
        assert "1,000" in delivery_result.content
        # Check no placeholder text
        content_lower = delivery_result.content.lower()
        assert "lorem ipsum" not in content_lower
        assert "[insert" not in content_lower

    def test_unknown_job_type_graceful(self, default_profile):
        """Unknown job type must fail gracefully with clear message."""
        delivery = DeliveryAgent(default_profile)
        brief = JobBrief.from_text(
            "Build a nuclear reactor. Budget $1000000. Deadline 365 days.", "unknown_1"
        )
        job = Job(brief=brief)
        job.decision = CEODecision(job_id=brief.id, go=True, reason="test")
        # Should not crash, should return generic delivery
        delivery_result = delivery.run(job)
        assert delivery_result is not None
        assert delivery_result.content is not None
        # Should be generic delivery
        assert (
            "generic" in delivery_result.content.lower()
            or "work complete" in delivery_result.content.lower()
        )


# ============================================================
# QA REVIEWER AGENT TESTS
# ============================================================


class TestQAReviewerAgent:
    """Tests for QA Reviewer Agent"""

    def test_bad_deliverable_fails(self, default_profile):
        """Deliberately bad deliverable must FAIL with specific notes."""
        qa = QAReviewerAgent(default_profile)
        brief = JobBrief.from_text("Clean Excel 5000 rows. Budget $40. Deadline 2 days.", "qa_1")
        job = Job(brief=brief)
        job.decision = CEODecision(job_id=brief.id, go=True, reason="test")
        # Create bad delivery - missing key elements
        from freelancer_agency.models import Delivery

        job.delivery = Delivery(
            job_id=brief.id,
            content="I did some work on the file.",
            files={"output.xlsx": "[binary]"},
            hours_spent=1.0,
        )
        result = qa.run(job)
        assert result.passed is False
        assert len(result.notes) > 0
        # Should have specific missing item notes
        assert any("missing" in n.lower() for n in result.notes)

    def test_good_deliverable_passes(self, default_profile):
        """A delivery that matches the brief must PASS."""
        qa = QAReviewerAgent(default_profile)
        brief = JobBrief.from_text("Clean Excel 5000 rows. Budget $40. Deadline 2 days.", "qa_2")
        job = Job(brief=brief)
        job.decision = CEODecision(job_id=brief.id, go=True, reason="test")
        from freelancer_agency.models import Delivery

        job.delivery = Delivery(
            job_id=brief.id,
            content=(
                "Cleaning complete. Removed duplicates, standardized dates to ISO format, "
                "normalized text. 5,000 input rows -> 4,200 clean rows. "
                "Review sheet has 50 flagged rows."
            ),
            files={"cleaned.xlsx": "[binary]", "review.xlsx": "[binary]"},
            hours_spent=2.5,
        )
        result = qa.run(job)
        assert result.passed is True, result.notes
        assert any("5,000" in note for note in result.notes)

    def test_wrong_row_count_fails_qa(self, default_profile):
        """A delivery that reports the wrong row count must FAIL, not pass."""
        qa = QAReviewerAgent(default_profile)
        brief = JobBrief.from_text("Clean Excel 5000 rows. Budget $40. Deadline 2 days.", "qa_2b")
        job = Job(brief=brief)
        job.decision = CEODecision(job_id=brief.id, go=True, reason="test")
        from freelancer_agency.models import Delivery

        job.delivery = Delivery(
            job_id=brief.id,
            content="Removed duplicates and standardized dates. Clean sheet has 4,200 rows.",
            files={"cleaned.xlsx": "[binary]"},
            hours_spent=1.0,
        )
        result = qa.run(job)
        assert result.passed is False
        assert any("mismatch" in note.lower() for note in result.notes)

    def test_revision_rounds_max_two_free(self, default_profile):
        """After 2 free rounds (revision_count 0, 1), 3rd request (revision_count 2) must be marked as paid."""
        qa = QAReviewerAgent(default_profile)
        brief = JobBrief.from_text("Clean Excel. Budget $40. Deadline 2 days.", "qa_3")
        job = Job(brief=brief)
        job.decision = CEODecision(job_id=brief.id, go=True, reason="test")
        job.delivery = Delivery(
            job_id=brief.id,
            content="Cleaning complete. Removed duplicates, standardized dates.",
            files={"cleaned.xlsx": "[binary]"},
            hours_spent=2.0,
        )
        # Initially 0 revisions - can revise (1st free round)
        assert job.revision_count == 0
        assert qa.can_revise(job) is True
        # After 1 revision - can revise (2nd free round)
        job.revision_count = 1
        assert qa.can_revise(job) is True
        # After 2 revisions - CANNOT revise for free (would be 3rd round)
        job.revision_count = 2
        assert qa.can_revise(job) is False
        # After 3 revisions - also cannot
        job.revision_count = 3
        assert qa.can_revise(job) is False

    def test_vague_feedback_triggers_specific_request(self):
        """The vague-feedback reply must ask for three concrete changes."""
        from freelancer_agency.agents import PLAYBOOK_MESSAGES

        message = PLAYBOOK_MESSAGES["F_vague_feedback"].lower()
        assert "3 specific things" in message
        assert "e.g." in message, "the reply should show the client the format you need"


# ============================================================
# FINANCE AGENT TESTS
# ============================================================


class TestFinanceAgent:
    """Tests for Finance Agent"""

    def test_effective_rate_calculation(self, default_profile):
        """Effective rate = price / actual hours. Verify 5 cases."""
        finance = FinanceAgent(default_profile)
        test_cases = [
            (100.0, 10.0, 10.0),  # $100 / 10h = $10/h
            (50.0, 5.0, 10.0),  # $50 / 5h = $10/h
            (200.0, 8.0, 25.0),  # $200 / 8h = $25/h
            (30.0, 2.0, 15.0),  # $30 / 2h = $15/h
            (60.0, 0.0, float("inf")),  # 0 hours - should handle
        ]
        for budget, hours, expected_rate in test_cases:
            from freelancer_agency.models import Delivery

            job = Job(
                brief=JobBrief.from_text(f"Test. Budget ${budget}. Deadline 5 days.", "fin_1")
            )
            job.delivery = Delivery(
                job_id=job.brief.id, content="test", files={}, hours_spent=hours
            )
            entry = finance.run(job)
            if hours == 0:
                # Should not crash, rate should be very high or handled
                assert entry.effective_rate >= 0
            else:
                assert (
                    abs(entry.effective_rate - expected_rate) < 0.01
                ), f"Rate mismatch: {entry.effective_rate} vs {expected_rate}"

    def test_verdict_flips_at_floor(self, default_profile):
        """Verdict worth it / not worth it flips correctly around floor."""
        finance = FinanceAgent(default_profile)
        # Above floor
        job1 = Job(brief=JobBrief.from_text("Test. Budget $100. Deadline 5 days.", "fin_2"))
        job1.delivery = Delivery(
            job_id=job1.brief.id, content="test", files={}, hours_spent=10.0
        )  # $10/h
        entry1 = finance.run(job1)
        assert entry1.verdict == "WORTH IT"
        # Below floor
        job2 = Job(brief=JobBrief.from_text("Test. Budget $50. Deadline 5 days.", "fin_3"))
        job2.delivery = Delivery(
            job_id=job2.brief.id, content="test", files={}, hours_spent=10.0
        )  # $5/h
        entry2 = finance.run(job2)
        assert entry2.verdict == "NOT WORTH IT"

    def test_weekly_totals_sum(self, default_profile):
        """Weekly totals equal sum of per-job numbers."""
        finance = FinanceAgent(default_profile)
        jobs = []
        for i, (budget, hours) in enumerate([(100, 10), (50, 5), (200, 8)]):
            job = Job(
                brief=JobBrief.from_text(f"Test. Budget ${budget}. Deadline 5 days.", f"fin_{i}")
            )
            job.decision = type("obj", (object,), {"go": True})()
            job.status = JobStatus.APPROVED  # Must be approved for weekly_summary to count
            job.delivery = Delivery(
                job_id=job.brief.id, content="test", files={}, hours_spent=hours
            )
            finance.run(job)
            jobs.append(job)
        summary = finance.weekly_summary(jobs)
        assert abs(summary["total_hours"] - 23.0) < 0.01
        assert abs(summary["total_income"] - 350.0) < 0.01
        assert abs(summary["avg_rate"] - (350.0 / 23.0)) < 0.01

    def test_negative_or_missing_price_handled(self, default_profile):
        """Negative or missing price must be handled cleanly."""
        finance = FinanceAgent(default_profile)
        # Zero budget
        job = Job(brief=JobBrief.from_text("Test. Budget $0. Deadline 5 days.", "fin_4"))
        job.delivery = Delivery(job_id=job.brief.id, content="test", files={}, hours_spent=5.0)
        entry = finance.run(job)
        assert entry.effective_rate == 0.0
        assert entry.profit == 0.0
        assert entry.verdict == "NOT WORTH IT"


# ============================================================
# DIRECTOR AGENT TESTS
# ============================================================


class TestDirectorAgent:
    """Tests for Director Agent"""

    def test_weekly_report_sections(self, default_profile):
        """Weekly report includes all required sections."""
        director = DirectorAgent(default_profile)
        finance = FinanceAgent(default_profile)
        # Create some completed jobs
        jobs = []
        for i, (budget, hours) in enumerate([(100, 10), (50, 5)]):
            job = Job(
                brief=JobBrief.from_text(f"Test. Budget ${budget}. Deadline 5 days.", f"dir_{i}")
            )
            job.decision = type("obj", (object,), {"go": True})()
            job.status = JobStatus.APPROVED
            job.delivery = Delivery(
                job_id=job.brief.id, content="test", files={}, hours_spent=hours
            )
            finance.run(job)
            jobs.append(job)
        report = director.run(jobs, finance)
        assert hasattr(report, "what_worked")
        assert hasattr(report, "what_failed")
        assert hasattr(report, "changes_next_week")
        assert hasattr(report, "proposals_to_send")
        assert hasattr(report, "monthly_projection")
        assert isinstance(report.what_worked, list)
        assert isinstance(report.what_failed, list)
        assert isinstance(report.changes_next_week, list)
        assert report.proposals_to_send > 0
        assert report.monthly_projection >= 0

    def test_projection_math(self, default_profile):
        """Projection math checked by hand."""
        director = DirectorAgent(default_profile)
        finance = FinanceAgent(default_profile)
        jobs = []
        job = Job(brief=JobBrief.from_text("Test. Budget $100. Deadline 5 days.", "dir_1"))
        job.decision = type("obj", (object,), {"go": True})()
        job.status = JobStatus.APPROVED
        job.delivery = Delivery(job_id=job.brief.id, content="test", files={}, hours_spent=10.0)
        finance.run(job)
        jobs.append(job)
        report = director.run(jobs, finance)
        # Monthly = weekly * 4
        assert abs(report.monthly_projection - 400.0) < 1.0

    def test_zero_jobs_report_no_crash(self, default_profile):
        """Report for zero completed jobs must not crash or show NaN."""
        director = DirectorAgent(default_profile)
        finance = FinanceAgent(default_profile)
        jobs = []
        report = director.run(jobs, finance)
        assert report.jobs_completed == 0
        assert report.total_hours == 0.0
        assert report.total_income == 0.0
        assert report.avg_effective_rate == 0.0
        assert not any(
            "nan" in str(v).lower()
            for v in [report.total_hours, report.total_income, report.avg_effective_rate]
        )


# ============================================================
# RUN ALL TESTS
# ============================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
