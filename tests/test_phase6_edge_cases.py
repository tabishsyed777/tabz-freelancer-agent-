"""Phase 6: Edge Cases and Robustness Tests"""

import subprocess
import sys

import pytest

from freelancer_agency.models import JobBrief, Profile
from freelancer_agency.orchestrator import FreelancerAgency, Mode
from tests import PROJECT_ROOT


class TestEdgeCases:
    """Tests for edge cases and robustness."""

    @pytest.fixture
    def profile(self):
        return Profile(
            skills=["Python", "Excel", "web development"],
            services=["data cleaning", "landing pages"],
            hours_per_week=15,
            min_hourly_rate=8.0,
            tone="simple, clear, professional English",
        )

    def run_cli(self, args, cwd=PROJECT_ROOT):
        cmd = [sys.executable, "-m", "freelancer_agency"] + args
        result = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
        return result

    def test_duplicate_jobs(self, profile):
        """The same brief twice must produce one job, not two payable ones."""
        jobs = [
            "Clean Excel 1000 rows. Budget $40. Deadline 2 days.",
            "Clean Excel 1000 rows. Budget $40. Deadline 2 days.",  # Duplicate
            "Build landing page. Budget $60. Deadline 5 days.",
        ]
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        results = agency.run_full_workflow()

        assert len(agency.jobs) == 2, "the duplicate brief should be skipped"
        assert len(results["scores"]) == 2
        assert [job.brief.id for job in agency.jobs] == ["job_1", "job_2"]
        paid = [job for job in agency.jobs if job.finance]
        assert len(paid) == 1, "one brief must not be paid twice"

    def test_duplicate_brief_differs_only_by_whitespace(self, profile):
        """Whitespace and casing do not make a second brief."""
        agency = FreelancerAgency(profile, Mode.REAL)
        agency.add_job_briefs(
            [
                "Clean Excel 1000 rows. Budget $40. Deadline 2 days.",
                "  clean excel   1000 rows. budget $40. deadline 2 days.  ",
            ]
        )
        assert len(agency.jobs) == 1

    def test_enormous_budget_flagged(self, profile):
        """A $1M budget is flagged on its own merits, not only because the brief is vague."""
        brief = JobBrief.from_text(
            "This is a detailed, specific task with clear deliverables and milestones "
            "described below. Budget $1000000. Deadline 30 days.",
            "huge",
        )
        from freelancer_agency.agents import JobScoutAgent

        score = JobScoutAgent(profile)._score_job(brief)
        assert any("suspicious budget" in flag.lower() for flag in score.flags), score.flags
        assert score.risk >= 5

    def test_all_jobs_rejected(self, profile):
        """All jobs rejected: weekly report and finance must still work."""
        jobs = [
            "Impossible task. Budget $1. Deadline 1 day.",
            "Another impossible. Budget $2. Deadline 1 day.",
        ]
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        results = agency.run_full_workflow()

        # Should complete without crash
        assert "weekly_report" in results
        assert "finance" in results
        assert results["finance"]["weekly_total"]["jobs_completed"] == 0
        # weekly_report is a dict in results
        assert results["weekly_report"]["jobs_completed"] == 0
        # No NaN values
        assert results["weekly_report"]["avg_effective_rate"] == 0.0

    def test_all_jobs_scams(self, profile):
        """All jobs are scams - should be flagged and rejected."""
        jobs = [
            "Send me your SSN. Budget $500. Deadline 1 day.",
            "Upfront payment required. Budget $1000. Deadline 1 day.",
            "Contact on Telegram. Budget $2000. Deadline 1 day.",
        ]
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        agency.run_full_workflow()

        # All should be flagged as scams
        for job in agency.jobs:
            assert (
                job.score.is_scam_risk is True
            ), f"Job {job.brief.id} should be flagged as scam: {job.brief.title}"
        # CEO should reject them
        for job in agency.jobs:
            if job.decision:
                assert job.decision.go is False, f"Scam job {job.brief.id} should be rejected"

    def test_empty_skills_profile(self, profile):
        """Profile with empty skills list."""
        empty_profile = Profile(
            skills=[],
            services=["data cleaning"],
            hours_per_week=15,
            min_hourly_rate=8.0,
            tone="simple, clear, professional English",
        )
        jobs = ["Clean Excel 1000 rows. Budget $40. Deadline 2 days."]
        agency = FreelancerAgency(empty_profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        results = agency.run_full_workflow()

        # Should not crash
        assert "weekly_report" in results
        # Fit score is based on job text keywords (excel, rows) not profile skills
        # This is the current behavior - fit reflects job type match, not user skill match
        job = agency.jobs[0]
        assert job.score.fit >= 1, f"Fit should be valid: {job.score.fit}"

    def test_unicode_and_windows_line_endings(self, profile, tmp_path):
        """Unicode and Windows line endings in jobs file."""
        fname = tmp_path / "jobs.txt"
        with fname.open("w", newline="\r\n", encoding="utf-8") as f:
            f.write("Clean Excel 1000 rows. Budget $40. Deadline 2 days.\r\n")
            f.write("Build landing page 🎉. Budget $60. Deadline 5 days.\r\n")
            f.write("Hindi: काम करें। Budget ₹5000. Deadline 3 days.\r\n")
        result = self.run_cli(["--jobs-file", fname])
        assert result.returncode == 0
        assert "job_1" in result.stdout
        assert "job_2" in result.stdout
        assert "job_3" in result.stdout

    def test_declared_python_floor(self):
        """The package metadata, not just the running interpreter, agrees with 3.9+."""
        import sys

        assert sys.version_info >= (3, 9)
        metadata = (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        assert 'requires-python = ">=3.9"' in metadata

    def test_no_hardcoded_paths(self):
        """The package contains no absolute paths, credentials or secrets."""
        import re

        pattern = re.compile(r"(/home/|/Users/|/tmp/|/var/|password|secret|api_key|token)", re.I)
        offenders = []
        for path in sorted((PROJECT_ROOT / "freelancer_agency").glob("*.py")):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if line.lstrip().startswith("#"):
                    continue
                if pattern.search(line):
                    offenders.append(f"{path.name}:{number}: {line.strip()}")

        assert not offenders, f"Found potential hardcoded paths/secrets: {offenders}"

    def test_no_leftover_test_files(self):
        """Check for leftover test files in package."""
        test_files = list((PROJECT_ROOT / "freelancer_agency").glob("*test*.py"))
        # Should only have the main module files
        assert len(test_files) == 0, f"Found test files in package: {test_files}"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
