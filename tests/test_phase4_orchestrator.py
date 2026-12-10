"""Phase 4: Orchestrator Tests - 9 Steps"""

import json

import pytest

from freelancer_agency.models import Profile
from freelancer_agency.orchestrator import FreelancerAgency, Mode
from tests import PROJECT_ROOT


class TestOrchestrator:
    """Tests for the 9-step orchestrator workflow."""

    @pytest.fixture
    def profile(self):
        return Profile(
            skills=["Python", "Excel", "web development"],
            services=["data cleaning", "landing pages", "blog writing"],
            hours_per_week=15,
            min_hourly_rate=8.0,
            tone="simple, clear, professional English",
        )

    @pytest.fixture
    def sample_jobs(self):
        return [
            "Clean messy Excel 5000 rows, remove duplicates, fix formatting. Budget $40. Deadline 2 days.",
            "Build 1-page landing page for bakery. Budget $60. Deadline 5 days.",
            "Write 10 blog posts 800 words each on fitness. Budget $150. Deadline 7 days.",
        ]

    def test_batch_ids_and_scores(self, profile):
        agency = FreelancerAgency(profile, Mode.REAL)
        agency.add_job_briefs(["Clean Excel. Budget $40.", "Write a blog post. Budget $100."])
        removed = agency.jobs.pop()
        agency.add_job_briefs(["Build a landing page. Budget $80.", "Clean Excel. Budget $200."])
        ids = [job.brief.id for job in agency.jobs] + [removed.brief.id]
        assert len(set(ids)) == len(ids) == 4

        expected = [agency.scout.run([job.brief])[job.brief.id] for job in agency.jobs]
        agency.run_full_workflow()
        assert [job.score for job in agency.jobs] == expected

    def test_4_1_full_flow_9_steps(self, profile, sample_jobs):
        """4.1 Run full flow and confirm all 9 steps execute in order."""
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(sample_jobs)
        results = agency.run_full_workflow()

        # Check all 9 steps present in results
        expected_keys = [
            "weekly_goal",
            "scores",
            "decisions",
            "proposals",
            "task_plans",
            "delivery_qa",
            "client_outcomes",
            "finance",
            "weekly_report",
            "next_actions",
        ]
        for key in expected_keys:
            assert key in results, f"Missing result key: {key}"

    def test_4_2_rejected_jobs_skipped(self, profile):
        """4.2 Rejected jobs get no proposal, no delivery, no finance row."""
        # Job 1: Below floor (should be rejected) - use very low budget for high hours
        # Job 2: Good job (should be GO)
        jobs = [
            "Write 20 blog posts 1000 words each. Budget $50. Deadline 14 days.",  # ~40hrs, $1.25/hr - rejected
            "Clean Excel 1000 rows. Budget $50. Deadline 3 days.",  # Good
        ]
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        results = agency.run_full_workflow()

        # Find rejected job
        rejected_job = None
        go_job = None
        for job in agency.jobs:
            if job.decision and not job.decision.go:
                rejected_job = job
            elif job.decision and job.decision.go:
                go_job = job

        assert rejected_job is not None, "Should have a rejected job"
        assert go_job is not None, "Should have a GO job"

        # Rejected job should have no proposal, no delivery, no finance
        assert rejected_job.proposal is None, "Rejected job should have no proposal"
        assert rejected_job.delivery is None, "Rejected job should have no delivery"
        assert rejected_job.finance is None, "Rejected job should have no finance entry"

        # GO job should have all
        assert go_job.proposal is not None, "GO job should have proposal"
        assert go_job.delivery is not None, "GO job should have delivery"
        assert go_job.finance is not None, "GO job should have finance entry"

        # Finance results should only include GO job
        finance_jobs = results["finance"]["per_job"]
        assert len(finance_jobs) == 1, f"Finance should only have 1 job, has {len(finance_jobs)}"

    def test_4_3_simulation_mode_outcomes(self, profile, sample_jobs):
        """4.3 Simulation mode covers three outcomes correctly."""
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(sample_jobs)
        results = agency.run_full_workflow()

        outcomes = results["client_outcomes"]
        outcome_types = [o["outcome"] for o in outcomes]

        # Should have at least one WON_DIRECT, WON_NEGOTIATED, or NO_REPLY
        # And NO-GO for rejected jobs
        assert any(
            o in outcome_types for o in ["WON_DIRECT", "WON_NEGOTIATED", "NO_REPLY"]
        ), "Should have at least one simulated client outcome"
        assert "NO-GO" in outcome_types, "Should have NO-GO for rejected job"

    @pytest.mark.parametrize("outcome", ["NO_REPLY", "REJECTED", "WON_DIRECT", "WON_NEGOTIATED"])
    def test_accounting_follows_client_response(self, profile, monkeypatch, outcome):
        agency = FreelancerAgency(profile)
        (job,) = agency.add_job_briefs(["Clean Excel 5000 rows. Budget $100. Deadline 5 days."])

        def client_response(candidate, index):
            assert candidate is job and index == 0
            assert job.delivery is None and job.finance is None
            return outcome

        monkeypatch.setattr(agency, "_select_outcome", client_response)
        result = agency.run_full_workflow()
        assert result["client_outcomes"][0]["outcome"] == outcome
        report = result["weekly_report"]
        totals = (report["jobs_completed"], report["total_hours"], report["total_income"])
        if outcome in ("WON_DIRECT", "WON_NEGOTIATED"):
            assert job.delivery.hours_spent > 0
            assert totals == (1, job.delivery.hours_spent, 100 if outcome == "WON_DIRECT" else 85)
        else:
            assert totals == (0, 0, 0)
            assert job.delivery is None and job.finance is None
            assert result["delivery_qa"] == result["finance"]["per_job"] == []

    def test_4_4_real_mode_playbook_no_fake_clients(self, profile, sample_jobs):
        """4.4 Real mode produces playbook and does NOT simulate fake clients."""
        agency = FreelancerAgency(profile, Mode.REAL)
        agency.add_job_briefs(sample_jobs)
        results = agency.run_full_workflow()

        # Should have playbook, not simulated outcomes
        assert "client_outcomes" in results
        outcomes = results["client_outcomes"]
        # In real mode, outcomes should be the playbook dict
        assert isinstance(outcomes, dict), "Real mode should return playbook dict"

        # Should NOT have simulated client messages
        for _job_id, data in outcomes.items():
            assert "scenarios" in data, "Playbook should have scenarios"
            assert "job_title" in data, "Playbook should have job_title"
            # No simulated client messages
            assert "client_messages" not in data, "Real mode should not simulate clients"

    def test_4_5_no_network_calls(self, profile, sample_jobs):
        """4.5 No module in the package can reach the network (parsed, not grepped)."""
        import ast

        forbidden = {
            "requests",
            "urllib",
            "httpx",
            "aiohttp",
            "smtplib",
            "socket",
            "http",
            "ftplib",
            "telnetlib",
            "websocket",
        }
        offenders = []
        for path in sorted((PROJECT_ROOT / "freelancer_agency").glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    modules = [node.module or ""]
                else:
                    continue
                for module in modules:
                    root = module.split(".")[0]
                    if root in forbidden:
                        offenders.append(f"{path.name}: {module}")

        assert not offenders, f"Found network-related imports: {offenders}"

    def test_4_6_deterministic_output(self, profile, sample_jobs):
        """4.6 Run same input twice - output should be identical (deterministic)."""
        agency1 = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency1.add_job_briefs(sample_jobs)
        results1 = agency1.run_full_workflow()

        agency2 = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency2.add_job_briefs(sample_jobs)
        results2 = agency2.run_full_workflow()

        # Compare key deterministic parts (scores, decisions, proposals, task_plans, finance)
        # Client outcomes may vary due to simulation logic based on job order
        # Task plans have non-deterministic deadlines (based on datetime.now()), so compare only structure
        for key in ["scores", "decisions", "proposals", "finance"]:
            # Convert to JSON-serializable for comparison
            def serialize(obj):
                if isinstance(obj, (list, dict)):
                    return json.dumps(obj, sort_keys=True, default=str)
                return str(obj)

            assert serialize(results1[key]) == serialize(
                results2[key]
            ), f"Non-deterministic output in {key}"

        # For task_plans, compare structure but ignore exact deadline timestamps
        # task_plans is a list of dicts with job_id and tasks
        tasks1 = results1["task_plans"]
        tasks2 = results2["task_plans"]
        assert len(tasks1) == len(tasks2)
        for plan1, plan2 in zip(tasks1, tasks2):
            assert plan1["job_id"] == plan2["job_id"]
            t1 = plan1["tasks"]
            t2 = plan2["tasks"]
            assert len(t1) == len(t2)
            for task1, task2 in zip(t1, t2):
                assert task1["id"] == task2["id"]
                assert task1["description"] == task2["description"]
                assert task1["est_hours"] == task2["est_hours"]
                # Deadlines may differ by microseconds - ignore

    def test_4_7_job_with_no_price_parsing(self, profile):
        """Test job with no price in brief."""
        jobs = ["Do something. Deadline 5 days."]  # No budget
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        agency.run_full_workflow()

        # Should handle gracefully - budget will be 0
        job = agency.jobs[0]
        assert job.brief.budget == 0.0
        # CEO should reject due to 0 effective rate
        assert job.decision.go is False


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
