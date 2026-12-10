"""Phase 8: Regression Suite - pytest with coverage"""

import pytest

from freelancer_agency.agents import (
    CEOAgent,
    DeliveryAgent,
    FinanceAgent,
    ManagerAgent,
    QAReviewerAgent,
)
from freelancer_agency.models import (
    CEODecision,
    Delivery,
    Job,
    JobBrief,
    JobScore,
    Profile,
)
from freelancer_agency.orchestrator import FreelancerAgency, Mode


class TestRegression:
    """Regression tests - comprehensive coverage of all functionality."""

    @pytest.fixture
    def profile(self):
        return Profile(
            skills=["Python", "Excel", "web development", "writing", "data entry"],
            services=["data cleaning", "landing pages", "blog writing"],
            hours_per_week=15,
            min_hourly_rate=8.0,
            tone="simple, clear, professional English",
        )

    # Model tests
    def test_job_brief_from_text(self):
        """Test JobBrief parsing from various text formats."""
        text = "Clean Excel 5000 rows. Budget $40. Deadline 2 days."
        brief = JobBrief.from_text(text, "test_1")
        assert brief.budget == 40.0
        assert brief.deadline_days == 2
        assert brief.title == text

    @pytest.mark.parametrize(
        ("brief", "budget"),
        [
            ("$1,500", 1500),
            ("$1,500.50", 1500.50),
            ("$100", 100),
            ("$1,234,567", 1234567),
            ("$99.99", 99.99),
            ("We can spend $2,300.75 on this project.", 2300.75),
            ("We can discuss pricing tomorrow.", 0.0),
        ],
    )
    def test_budget_amounts(self, brief, budget):
        assert JobBrief.from_text(brief).budget == budget

    def test_job_brief_no_price(self):
        """Test JobBrief with no price."""
        text = "Clean Excel. Deadline 3 days."
        brief = JobBrief.from_text(text, "test_2")
        assert brief.budget == 0.0
        assert brief.deadline_days == 3

    def test_job_brief_no_deadline(self):
        """Test JobBrief with no deadline."""
        text = "Clean Excel. Budget $50."
        brief = JobBrief.from_text(text, "test_3")
        assert brief.budget == 50.0
        assert brief.deadline_days == 7  # default

    # Agent integration tests
    def test_full_pipeline_simulation(self, profile):
        """Test complete pipeline in simulation mode."""
        jobs = [
            "Clean Excel 5000 rows. Budget $40. Deadline 2 days.",
            "Build landing page. Budget $60. Deadline 5 days.",
        ]
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        results = agency.run_full_workflow()

        # Verify all steps completed
        assert "weekly_goal" in results
        assert "scores" in results
        assert "decisions" in results
        assert "proposals" in results
        assert "task_plans" in results
        assert "delivery_qa" in results
        assert "client_outcomes" in results
        assert "finance" in results
        assert "weekly_report" in results
        assert "next_actions" in results

    def test_full_pipeline_real_mode(self, profile):
        """Test complete pipeline in real mode."""
        jobs = [
            "Clean Excel 5000 rows. Budget $40. Deadline 2 days.",
        ]
        agency = FreelancerAgency(profile, Mode.REAL)
        agency.add_job_briefs(jobs)
        results = agency.run_full_workflow()

        assert "weekly_goal" in results
        assert "proposals" in results
        assert "client_outcomes" in results
        assert isinstance(results["client_outcomes"], dict)

    # Edge case regression tests
    def test_very_long_job_description(self, profile):
        """Test handling of very long job descriptions."""
        long_desc = "A" * 10000
        jobs = [f"{long_desc}. Budget $100. Deadline 5 days."]
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        results = agency.run_full_workflow()
        assert results is not None

    def test_special_characters_in_job(self, profile):
        """Test special characters in job descriptions."""
        jobs = [
            "Job with 🎉 emoji. Budget $50. Deadline 2 days.",
            "Job with \"quotes\" and 'apostrophes'. Budget $60. Deadline 3 days.",
            "Job with newline\nhere. Budget $70. Deadline 4 days.",
        ]
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        results = agency.run_full_workflow()
        assert len(results["scores"]) == 3

    def test_zero_budget_job(self, profile):
        """Test job with zero budget."""
        jobs = ["Free work. Budget $0. Deadline 1 day."]
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        agency.run_full_workflow()
        # Should be rejected
        job = agency.jobs[0]
        assert job.decision.go is False

    def test_very_high_budget_job(self, profile):
        """Test job with very high budget."""
        jobs = ["Easy task. Budget $1000000. Deadline 1 day."]
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        agency.run_full_workflow()
        # Should be flagged as high risk
        job = agency.jobs[0]
        assert job.score.risk >= 6 or job.score.is_scam_risk

    # Finance edge cases
    def test_finance_zero_hours(self, profile):
        """Test finance with zero hours."""
        finance = FinanceAgent(profile)
        job = Job(brief=JobBrief.from_text("Test. Budget $100. Deadline 5 days.", "fin_1"))
        job.delivery = Delivery(job_id=job.brief.id, content="test", files={}, hours_spent=0.0)
        entry = finance.run(job)
        assert entry.effective_rate >= 0  # Should not crash

    def test_finance_negative_budget(self, profile):
        """Test finance with negative budget (edge case)."""
        finance = FinanceAgent(profile)
        job = Job(brief=JobBrief.from_text("Test. Budget $100. Deadline 5 days.", "fin_2"))
        job.brief.budget = -50.0  # Manually set negative
        job.delivery = Delivery(job_id=job.brief.id, content="test", files={}, hours_spent=5.0)
        entry = finance.run(job)
        assert entry.profit == -50.0
        assert entry.verdict == "NOT WORTH IT"

    # QA edge cases
    def test_qa_multiple_revisions(self, profile):
        """Test QA with multiple revision rounds - max 2 free rounds (revision_count 0, 1)."""
        qa = QAReviewerAgent(profile)
        brief = JobBrief.from_text("Test. Budget $100. Deadline 5 days.", "qa_1")
        job = Job(brief=brief)
        job.decision = CEODecision(job_id=brief.id, go=True, reason="test")
        job.delivery = Delivery(
            job_id=brief.id,
            content="Test delivery with all required elements.",
            files={},
            hours_spent=5.0,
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

    # CEO decision edge cases
    def test_ceo_exact_floor_boundary(self, profile):
        """At exactly the floor, only the burnout rule can change the answer."""
        ceo = CEOAgent(profile)
        brief = JobBrief.from_text("Test. Budget $80. Deadline 2 days.", "ceo_1")
        goal = ceo._calculate_weekly_goal()

        small = Job(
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
        assert ceo._decide(small, goal).go is True

        large = Job(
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
        large_decision = ceo._decide(large, goal)
        assert large_decision.go is False
        assert "too close" in large_decision.reason.lower()

    # Manager edge cases
    def test_manager_tight_deadline_tasks(self, profile):
        """Test manager creates tasks within tight deadline."""
        manager = ManagerAgent(profile)
        brief = JobBrief.from_text("Quick task. Budget $50. Deadline 1 day.", "mgr_1")
        job = Job(brief=brief)
        job.decision = CEODecision(job_id=brief.id, go=True, reason="test")
        task_plans = manager.run([job])
        tasks = task_plans[brief.id]

        # All task deadlines should be within 1 day (+ small buffer)
        from datetime import datetime, timedelta

        max_deadline = datetime.now() + timedelta(days=2)
        for task in tasks:
            assert task.deadline <= max_deadline, f"Task {task.id} exceeds deadline"

    # Delivery edge cases
    def test_delivery_all_job_types(self, profile):
        """Test delivery generates output for all job types."""
        delivery = DeliveryAgent(profile)

        # Excel
        job1 = Job(brief=JobBrief.from_text("Clean Excel. Budget $40. Deadline 2 days.", "d1"))
        job1.decision = CEODecision(job_id="d1", go=True, reason="test")
        result1 = delivery.run(job1)
        assert "clean" in result1.content.lower() or "duplicate" in result1.content.lower()

        # Landing page
        job2 = Job(
            brief=JobBrief.from_text("Build landing page. Budget $60. Deadline 5 days.", "d2")
        )
        job2.decision = CEODecision(job_id="d2", go=True, reason="test")
        result2 = delivery.run(job2)
        assert "html" in str(result2.files).lower()

        # Blog
        job3 = Job(
            brief=JobBrief.from_text("Write blog posts. Budget $150. Deadline 7 days.", "d3")
        )
        job3.decision = CEODecision(job_id="d3", go=True, reason="test")
        result3 = delivery.run(job3)
        assert "word" in result3.content.lower() or "post" in result3.content.lower()

    # Orchestrator output serialization
    def test_results_json_serializable(self, profile):
        """Test that all results are JSON serializable."""
        import json

        jobs = ["Clean Excel. Budget $40. Deadline 2 days."]
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        results = agency.run_full_workflow()

        # Should be able to serialize to JSON
        json_str = json.dumps(results, default=str)
        assert len(json_str) > 100

        # Should be able to deserialize
        parsed = json.loads(json_str)
        assert "weekly_goal" in parsed


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
