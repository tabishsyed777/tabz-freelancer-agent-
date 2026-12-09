"""Phase 6: Edge Cases and Robustness Tests"""
from tests import PROJECT_ROOT
import pytest
import sys
import subprocess
from freelancer_agency.models import Profile, JobBrief, Job, JobStatus
from freelancer_agency.orchestrator import FreelancerAgency, Mode


class TestEdgeCases:
    """Tests for edge cases and robustness."""

    @pytest.fixture
    def profile(self):
        return Profile(
            skills=["Python", "Excel", "web development"],
            services=["data cleaning", "landing pages"],
            hours_per_week=15,
            min_hourly_rate=8.0,
            tone="simple, clear, professional English"
        )

    def run_cli(self, args, cwd=PROJECT_ROOT):
        cmd = [sys.executable, "-m", "freelancer_agency"] + args
        result = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
        return result

    def test_duplicate_jobs(self, profile):
        """Duplicate jobs in same file should be handled."""
        jobs = [
            "Clean Excel 1000 rows. Budget $40. Deadline 2 days.",
            "Clean Excel 1000 rows. Budget $40. Deadline 2 days.",  # Duplicate
            "Build landing page. Budget $60. Deadline 5 days.",
        ]
        agency = FreelancerAgency(profile, Mode.FULL_SIMULATION)
        agency.add_job_briefs(jobs)
        results = agency.run_full_workflow()
        
        # Should process all 3 jobs (each gets unique ID)
        assert len(agency.jobs) == 3
        assert len(results["scores"]) == 3

    def test_enormous_budget_flagged(self, profile):
        """Job with enormous budget ($1M) should be flagged as suspicious."""
        brief = JobBrief.from_text("Easy task. Budget $1000000. Deadline 1 day.", "huge")
        # The scout should flag this - check if risk is high or flags contain suspicious
        from freelancer_agency.agents import JobScoutAgent
        scout = JobScoutAgent(profile)
        score = scout._score_job(brief)
        # Should have high risk or suspicious flag
        assert score.risk >= 6 or any("suspicious" in f.lower() or "unrealistic" in f.lower() for f in score.flags)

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
        results = agency.run_full_workflow()
        
        # All should be flagged as scams
        for job in agency.jobs:
            assert job.score.is_scam_risk is True, f"Job {job.brief.id} should be flagged as scam: {job.brief.title}"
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
            tone="simple, clear, professional English"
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
        with fname.open("w", newline='\r\n', encoding='utf-8') as f:
            f.write("Clean Excel 1000 rows. Budget $40. Deadline 2 days.\r\n")
            f.write("Build landing page 🎉. Budget $60. Deadline 5 days.\r\n")
            f.write("Hindi: काम करें। Budget ₹5000. Deadline 3 days.\r\n")
        result = self.run_cli(["--jobs-file", fname])
        assert result.returncode == 0
        assert "job_1" in result.stdout
        assert "job_2" in result.stdout
        assert "job_3" in result.stdout

    def test_python_version(self):
        """Test runs on current Python version."""
        import sys
        version = sys.version_info
        assert version.major == 3 and version.minor >= 9, f"Requires Python 3.9+, got {version}"

    def test_no_hardcoded_paths(self):
        """Check for hardcoded paths, secrets, or leftover test files."""
        import subprocess
        result = subprocess.run(
            ["grep", "-r", "--include=*.py", 
             "-E", "/home/|/Users/|/tmp/|/var/|password|secret|api_key|token",
             "freelancer_agency/"],
            capture_output=True, text=True,
            cwd=PROJECT_ROOT
        )
        output = result.stdout.strip()
        # Filter out false positives (comments, strings in sample data)
        lines = []
        for l in output.split('\n'):
            l = l.strip()
            if not l or l.startswith('#'):
                continue
            # Allow in test files
            if 'test_' in l:
                continue
            # Allow in sample data (like "password" in form placeholder)
            if 'placeholder' in l.lower():
                continue
            lines.append(l)
        
        assert len(lines) == 0, f"Found potential hardcoded paths/secrets: {lines}"

    def test_no_leftover_test_files(self):
        """Check for leftover test files in package."""
        test_files = list((PROJECT_ROOT / "freelancer_agency").glob("*test*.py"))
        # Should only have the main module files
        assert len(test_files) == 0, f"Found test files in package: {test_files}"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])