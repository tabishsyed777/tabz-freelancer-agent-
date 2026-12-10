"""Phase 5: CLI and Input Handling Tests"""

import json
import subprocess
import sys

import pytest

from freelancer_agency import cli
from freelancer_agency.models import JobBrief
from tests import PROJECT_ROOT


class TestCLI:
    """Tests for CLI and input handling."""

    def run_cli(self, args, cwd=PROJECT_ROOT):
        """Run CLI command and return result."""
        cmd = [sys.executable, "-m", "freelancer_agency", *[str(a) for a in args]]
        return subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, timeout=120)

    def test_default_run_with_builtin_jobs(self):
        """Default run with built-in jobs should work."""
        result = self.run_cli([])
        assert result.returncode == 0, f"Default run failed: {result.stderr}"
        assert "STEP 1 - CEO" in result.stdout
        assert "STEP 9 - DIRECTOR" in result.stdout

    def test_real_mode_default_briefs_have_zero_actuals(self, tmp_path):
        output = tmp_path / "real.json"
        result = self.run_cli(["--mode", "real", "--output", output])
        assert result.returncode == 0, result.stderr
        assert {"Jobs Completed: 0", "Total Hours: 0.0", "Total Income: $0"} <= set(
            result.stdout.splitlines()
        )
        data = json.loads(output.read_text())
        assert data["proposals"] and data["client_outcomes"]
        assert data["task_plans"] == data["delivery_qa"] == data["finance"]["per_job"] == []
        for section, keys in [
            (data["weekly_report"], ("jobs_completed", "total_hours", "total_income")),
            (data["finance"]["weekly_total"], ("jobs_completed", "hours", "income")),
        ]:
            assert tuple(section[key] for key in keys) == (0, 0, 0)

    def test_jobs_file_normal(self, tmp_path):
        """--jobs-file with 3 normal jobs."""
        fname = tmp_path / "jobs.txt"
        with fname.open("w", encoding="utf-8") as handle:
            handle.write("Clean Excel 5000 rows. Budget $40. Deadline 2 days.\n")
            handle.write("Build landing page. Budget $60. Deadline 5 days.\n")
            handle.write("Write 5 blog posts. Budget $150. Deadline 7 days.\n")
        result = self.run_cli(["--jobs-file", fname])
        assert result.returncode == 0, f"Jobs file failed: {result.stderr}"
        for job_id in ("job_1", "job_2", "job_3"):
            assert job_id in result.stdout

    def test_jobs_file_empty_is_an_error(self, tmp_path):
        """An empty --jobs-file must fail loudly instead of running demo briefs."""
        fname = tmp_path / "jobs.txt"
        fname.touch()
        result = self.run_cli(["--jobs-file", fname])
        assert result.returncode != 0, "empty jobs file should be an error"
        assert "Using default job briefs" not in result.stdout
        assert "no job briefs found" in result.stderr

    def test_jobs_file_blank_lines(self, tmp_path):
        """--jobs-file with blank lines and comments."""
        fname = tmp_path / "jobs.txt"
        with fname.open("w", encoding="utf-8") as handle:
            handle.write("# This is a comment\n")
            handle.write("\n")
            handle.write("Clean Excel. Budget $40. Deadline 2 days.\n")
            handle.write("   \n")
            handle.write("Build landing page. Budget $60. Deadline 5 days.\n")
        result = self.run_cli(["--jobs-file", fname])
        assert result.returncode == 0
        assert "job_1" in result.stdout
        assert "job_2" in result.stdout

    def test_jobs_file_one_job(self, tmp_path):
        """--jobs-file with 1 job."""
        fname = tmp_path / "jobs.txt"
        with fname.open("w", encoding="utf-8") as handle:
            handle.write("Clean Excel. Budget $40. Deadline 2 days.\n")
        result = self.run_cli(["--jobs-file", fname])
        assert result.returncode == 0
        assert "job_1" in result.stdout

    def test_jobs_file_many_jobs(self, tmp_path):
        """--jobs-file with many jobs (100)."""
        fname = tmp_path / "jobs.txt"
        with fname.open("w", encoding="utf-8") as handle:
            for index in range(100):
                handle.write(f"Job {index}: Task {index}. Budget ${10 + index}. Deadline 3 days.\n")
        result = self.run_cli(["--jobs-file", fname])
        assert result.returncode == 0
        assert "job_100" in result.stdout or "job_99" in result.stdout

    def test_jobs_file_missing(self, tmp_path):
        """A missing jobs file is reported cleanly, without a traceback."""
        result = self.run_cli(["--jobs-file", tmp_path / "missing.txt"])
        assert result.returncode != 0, "Should fail with missing file"
        assert "Traceback" not in result.stderr
        assert "jobs file not found" in result.stderr

    def test_jobs_file_binary(self, tmp_path):
        """A non-UTF-8 file is reported cleanly, without a traceback."""
        fname = tmp_path / "jobs.bin"
        fname.write_bytes(b"\x00\x01\x02\x03\xff\xfe\xfd")
        result = self.run_cli(["--jobs-file", fname])
        assert result.returncode != 0
        assert "Traceback" not in result.stderr
        assert "not valid UTF-8" in result.stderr

    def test_job_line_formats(self):
        """Currency-marked and currency-suffixed amounts parse; bare numbers do not."""
        test_cases = [
            ("$80", 80.0),
            ("80 USD", 80.0),
            ("USD 80", 80.0),
            ("Budget: $80", 80.0),
            ("Rs 5000", 5000.0),
            ("₹5000", 5000.0),
            ("€80", 80.0),
            ("80", 0.0),  # a bare number is too ambiguous to trust as a price
        ]
        for text, expected in test_cases:
            brief = JobBrief.from_text(f"Test job. {text}. Deadline 3 days.", "test")
            assert (
                brief.budget == expected
            ), f"Failed to parse '{text}': got {brief.budget}, expected {expected}"

    def test_deadline_parsing(self):
        """Days, weeks and hours all resolve to a day count."""
        test_cases = [("3 days", 3), ("1 week", 7), ("48 hours", 2), ("2 days", 2), ("1 day", 1)]
        for text, expected in test_cases:
            brief = JobBrief.from_text(f"Test job. Budget $100. {text}.", "test")
            assert brief.deadline_days == expected, f"{text}: got {brief.deadline_days}"

    def test_output_json(self, tmp_path):
        """--output results.json should produce valid JSON."""
        jobs_file = tmp_path / "jobs.txt"
        with jobs_file.open("w", encoding="utf-8") as handle:
            handle.write("Clean Excel. Budget $40. Deadline 2 days.\n")

        output_file = tmp_path / "jobs.json"
        result = self.run_cli(["--jobs-file", jobs_file, "--output", output_file])
        assert result.returncode == 0, f"Output failed: {result.stderr}"

        data = json.loads(output_file.read_text())
        for key in ("weekly_goal", "scores", "decisions", "finance"):
            assert key in data
        assert len(data["scores"]) >= 1

    def test_output_refuses_to_overwrite_without_force(self, tmp_path):
        """--output must not clobber an existing file unless --force is given."""
        jobs_file = tmp_path / "jobs.txt"
        jobs_file.write_text("Job 1. Budget $40. Deadline 2 days.\n", encoding="utf-8")
        output_file = tmp_path / "jobs.json"
        output_file.write_text('{"keep": true}', encoding="utf-8")

        result = self.run_cli(["--jobs-file", jobs_file, "--output", output_file])
        assert result.returncode != 0
        assert "already exists" in result.stderr
        assert json.loads(output_file.read_text()) == {"keep": True}

    def test_output_overwrites_with_force(self, tmp_path):
        """--force is the explicit opt-in to replace an existing report."""
        jobs_file = tmp_path / "jobs.txt"
        jobs_file.write_text("Job 1. Budget $40. Deadline 2 days.\n", encoding="utf-8")
        output_file = tmp_path / "jobs.json"
        output_file.write_text('{"keep": true}', encoding="utf-8")

        result = self.run_cli(["--jobs-file", jobs_file, "--output", output_file, "--force"])
        assert result.returncode == 0, result.stderr
        data = json.loads(output_file.read_text())
        assert "weekly_goal" in data
        assert data.get("keep") != "original"

    def test_output_parent_missing(self, tmp_path):
        """An unwritable output path is a clean input error."""
        jobs_file = tmp_path / "jobs.txt"
        jobs_file.write_text("Job 1. Budget $40. Deadline 2 days.\n", encoding="utf-8")
        result = self.run_cli(
            ["--jobs-file", jobs_file, "--output", tmp_path / "nope" / "report.json"]
        )
        assert result.returncode != 0
        assert "Traceback" not in result.stderr

    @pytest.mark.parametrize("value", ["0", "-5"])
    def test_hours_rejects_invalid_values(self, value):
        """Zero or negative availability is a usage error, not a silent run."""
        result = self.run_cli(["--hours", value, "--jobs", "Test. Budget $100. Deadline 3 days."])
        assert result.returncode != 0
        assert "hours per week" in result.stderr

    def test_hours_accepts_one(self):
        result = self.run_cli(["--hours", "1", "--jobs", "Test. Budget $100. Deadline 3 days."])
        assert result.returncode == 0

    @pytest.mark.parametrize("value", ["0", "-1"])
    def test_rate_rejects_invalid_values(self, value):
        """A zero or negative floor would make every job look profitable."""
        result = self.run_cli(["--rate", value, "--jobs", "Test. Budget $100. Deadline 3 days."])
        assert result.returncode != 0
        assert "minimum hourly rate" in result.stderr

    def test_rate_accepts_high_value(self):
        result = self.run_cli(["--rate", "1000", "--jobs", "Test. Budget $100. Deadline 3 days."])
        assert result.returncode == 0

    def test_skills_requires_a_value(self):
        """--skills with no value is rejected by argparse."""
        result = self.run_cli(["--skills"])
        assert result.returncode != 0
        assert "expected at least one argument" in result.stderr

    def test_special_characters(self, tmp_path):
        """Test jobs with special characters."""
        special_jobs = [
            "Job with emoji 🎉🚀. Budget $50. Deadline 2 days.",
            "Job with Hindi: काम करें। Budget ₹5000. Deadline 3 days.",
            "Job with quotes: \"quoted\" and 'single'. Budget $60. Deadline 2 days.",
            "Job with $ in text: Cost is $10 per item. Budget $100. Deadline 5 days.",
        ]
        fname = tmp_path / "jobs.txt"
        fname.write_text("\n".join(special_jobs) + "\n", encoding="utf-8")
        result = self.run_cli(["--jobs-file", fname])
        assert result.returncode == 0
        assert "STEP 1 - CEO" in result.stdout

    def test_long_line(self, tmp_path):
        """Test very long job line (5000 characters)."""
        long_desc = "A" * 5000
        fname = tmp_path / "jobs.txt"
        fname.write_text(f"{long_desc}. Budget $100. Deadline 5 days.\n", encoding="utf-8")
        result = self.run_cli(["--jobs-file", fname])
        assert result.returncode == 0

    def test_identical_briefs_in_a_file_are_deduplicated(self, tmp_path):
        """The same line twice must not become two proposals."""
        fname = tmp_path / "jobs.txt"
        brief = "Clean Excel 5000 rows, all detail included. Budget $100. Deadline 5 days."
        fname.write_text(f"{brief}\n{brief}\n", encoding="utf-8")
        result = self.run_cli(["--jobs-file", fname, "--mode", "real"])
        assert result.returncode == 0
        assert "job_1" in result.stdout
        assert "job_2" not in result.stdout

    def test_ctrl_c_returns_130(self, monkeypatch, capsys):
        """Ctrl+C during a run exits 130 and writes nothing."""
        from freelancer_agency import orchestrator

        def interrupt(self):
            raise KeyboardInterrupt

        monkeypatch.setattr(orchestrator.FreelancerAgency, "run_full_workflow", interrupt)
        code = cli.main(["--mode", "real", "--jobs", "Test. Budget $100. Deadline 3 days."])
        assert code == 130
        assert "Interrupted" in capsys.readouterr().err


class TestCLIUnits:
    """In-process tests for the parsing and file handling that subprocess runs cannot cover."""

    def make_args(self, argv):
        return cli.build_parser().parse_args(argv)

    def test_load_jobs_skips_comments_blank_lines_and_bom(self, tmp_path):
        fname = tmp_path / "jobs.txt"
        fname.write_text(
            "\ufeff# a comment\n\nClean Excel. Budget $40. Deadline 2 days.\n   \n",
            encoding="utf-8",
        )
        assert cli.load_jobs_from_file(str(fname)) == ["Clean Excel. Budget $40. Deadline 2 days."]

    def test_load_jobs_missing_file_raises_input_error(self, tmp_path):
        with pytest.raises(cli.InputError, match="not found"):
            cli.load_jobs_from_file(str(tmp_path / "nope.txt"))

    def test_load_jobs_directory_raises_input_error(self, tmp_path):
        with pytest.raises(cli.InputError, match="directory"):
            cli.load_jobs_from_file(str(tmp_path))

    def test_load_jobs_non_utf8_raises_input_error(self, tmp_path):
        fname = tmp_path / "jobs.txt"
        fname.write_bytes(b"\xff\xfe\x00bad")
        with pytest.raises(cli.InputError, match="UTF-8"):
            cli.load_jobs_from_file(str(fname))

    def test_collect_briefs_uses_defaults_only_when_nothing_is_named(self):
        args = self.make_args([])
        assert cli.collect_briefs(args) == cli.get_default_jobs()

    def test_collect_briefs_empty_file_raises(self, tmp_path):
        fname = tmp_path / "jobs.txt"
        fname.write_text("", encoding="utf-8")
        args = self.make_args(["--jobs-file", str(fname)])
        with pytest.raises(cli.InputError, match="no job briefs"):
            cli.collect_briefs(args)

    def test_collect_briefs_drops_blank_arguments(self):
        args = self.make_args(["--jobs", "   ", "Clean Excel. Budget $40. Deadline 2 days."])
        assert cli.collect_briefs(args) == ["Clean Excel. Budget $40. Deadline 2 days."]

    def test_collect_briefs_combines_jobs_and_file(self, tmp_path):
        fname = tmp_path / "jobs.txt"
        fname.write_text("Build landing page. Budget $60. Deadline 5 days.\n", encoding="utf-8")
        args = self.make_args(
            ["--jobs", "Clean Excel. Budget $40. Deadline 2 days.", "--jobs-file", str(fname)]
        )
        assert cli.collect_briefs(args) == [
            "Clean Excel. Budget $40. Deadline 2 days.",
            "Build landing page. Budget $60. Deadline 5 days.",
        ]

    def test_write_output_refuses_existing_file(self, tmp_path):
        output = tmp_path / "report.json"
        output.write_text('{"keep": true}', encoding="utf-8")
        with pytest.raises(cli.InputError, match="already exists"):
            cli.write_output(str(output), {"new": 1}, force=False)
        assert output.read_text(encoding="utf-8") == '{"keep": true}'

    def test_write_output_force_is_atomic(self, tmp_path):
        output = tmp_path / "report.json"
        cli.write_output(str(output), {"new": 1}, force=False)
        cli.write_output(str(output), {"new": 2}, force=True)
        assert json.loads(output.read_text(encoding="utf-8")) == {"new": 2}
        assert not (tmp_path / "report.json.tmp").exists()

    def test_write_output_unwritable_path_raises(self, tmp_path):
        with pytest.raises(cli.InputError, match="could not write"):
            cli.write_output(str(tmp_path / "missing" / "report.json"), {}, force=True)

    @pytest.mark.parametrize("argv", [["--hours", "0"], ["--rate", "0"], ["--hours", "x"]])
    def test_parser_rejects_invalid_numbers(self, argv):
        with pytest.raises(SystemExit) as excinfo:
            cli.parse_args(argv)
        assert excinfo.value.code == 2

    def test_parser_defaults(self):
        args = cli.parse_args([])
        assert (args.mode, args.hours, args.rate, args.force) == ("simulation", 15, 8.0, False)


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
