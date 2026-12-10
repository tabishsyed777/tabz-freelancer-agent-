"""Phase 1: Setup and Structure Tests"""

import subprocess
import sys

import pytest

from tests import PROJECT_ROOT


class TestPhase1Setup:
    """Test the project structure and basic setup."""

    def test_1_1_file_tree_exists(self):
        """1.1 List the file tree. Confirm all required files exist."""
        base = PROJECT_ROOT / "freelancer_agency"
        required_files = [
            "__init__.py",
            "__main__.py",
            "models.py",
            "agents.py",
            "orchestrator.py",
            "cli.py",
        ]
        for filename in required_files:
            assert (base / filename).exists(), f"Missing required file: {filename}"

    def test_1_2_help_command(self):
        """1.2 Run help command and confirm all flags listed."""
        result = subprocess.run(
            [sys.executable, "-m", "freelancer_agency", "--help"],
            capture_output=True,
            text=True,
            cwd=PROJECT_ROOT,
        )
        assert result.returncode == 0, "Help command failed"
        output = result.stdout
        required_flags = [
            "--mode",
            "--jobs",
            "--jobs-file",
            "--hours",
            "--rate",
            "--skills",
            "--services",
            "--output",
        ]
        for flag in required_flags:
            assert flag in output, f"Flag {flag} not found in help output"

    def test_1_3_import_all_modules(self):
        """1.3 Import every module in a clean Python process."""
        # This test runs in a subprocess to ensure clean import
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import freelancer_agency.models; "
                "import freelancer_agency.agents; "
                "import freelancer_agency.orchestrator; "
                "import freelancer_agency.cli; "
                "print('OK')",
            ],
            capture_output=True,
            text=True,
            cwd=PROJECT_ROOT,
        )
        assert result.returncode == 0, f"Import failed: {result.stderr}"
        assert "OK" in result.stdout

    def test_1_4_compileall_passes(self, tmp_path):
        """1.4 Run compileall - no syntax errors."""
        result = subprocess.run(
            [
                sys.executable,
                "-X",
                f"pycache_prefix={tmp_path}",
                "-m",
                "compileall",
                "-q",
                "freelancer_agency/",
            ],
            capture_output=True,
            text=True,
            cwd=PROJECT_ROOT,
        )
        assert result.returncode == 0, f"compileall failed: {result.stderr}"

    def test_1_5_clean_venv_no_hidden_deps(self):
        """1.5 Test that the package runs with only stdlib (no external deps in pyproject.toml required)."""
        # Check pyproject.toml has no required dependencies
        # Python 3.9 uses tomllib in 3.11+, so parse manually
        content = (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        # Check for dependencies array - should be empty or not present
        assert (
            "dependencies = []" in content or "dependencies =[]" in content
        ), "pyproject.toml should have empty dependencies"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
