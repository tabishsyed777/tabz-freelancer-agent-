"""Command-line interface for the Freelancer Agency."""

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

from .models import Profile
from .orchestrator import FreelancerAgency, Mode


class InputError(ValueError):
    """Raised for bad user input so the CLI can report it without a traceback."""


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a whole number") from None
    if parsed < 1:
        raise argparse.ArgumentTypeError("hours per week must be at least 1")
    return parsed


def _positive_rate(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a number") from None
    if parsed <= 0:
        raise argparse.ArgumentTypeError("minimum hourly rate must be greater than 0")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Freelancer Agency - Multi-agent freelance job management system",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Run full simulation with default jobs
  python -m freelancer_agency

  # Run with custom job briefs
  python -m freelancer_agency --jobs "Clean Excel, 5000 rows, \\$40, 2 days" "Landing page, \\$60, 5 days"

  # Run in real mode (proposals + playbook only)
  python -m freelancer_agency --mode real --jobs "Your job brief here"

  # Load jobs from file (one per line)
  python -m freelancer_agency --jobs-file jobs.txt
        """,
    )

    parser.add_argument(
        "--mode",
        choices=["simulation", "real"],
        default="simulation",
        help="Run mode: simulation (full lifecycle) or real (proposals + playbook)",
    )
    parser.add_argument("--jobs", nargs="+", help="Job briefs as command-line arguments")
    parser.add_argument("--jobs-file", help="Path to file with job briefs (one per line)")
    parser.add_argument(
        "--hours",
        type=_positive_int,
        default=15,
        help="Hours per week available (default: 15)",
    )
    parser.add_argument(
        "--rate",
        type=_positive_rate,
        default=8.0,
        help="Minimum hourly rate (default: 8.0)",
    )
    parser.add_argument(
        "--skills",
        nargs="+",
        default=["Python", "basic web development", "content writing", "data entry", "Excel"],
        help="Your skills",
    )
    parser.add_argument(
        "--services",
        nargs="+",
        default=["blog writing", "Excel data cleaning", "simple landing pages"],
        help="Services you offer",
    )
    parser.add_argument("--output", help="Output results to JSON file")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow --output to overwrite an existing file",
    )
    return parser


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    return build_parser().parse_args(argv)


def load_jobs_from_file(filepath: str) -> list[str]:
    """Load job briefs from a UTF-8 text file, one brief per line."""
    path = Path(filepath)
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise InputError(f"jobs file not found: {filepath}") from None
    except IsADirectoryError:
        raise InputError(f"jobs file is a directory, not a file: {filepath}") from None
    except UnicodeDecodeError:
        raise InputError(f"jobs file is not valid UTF-8 text: {filepath}") from None
    except OSError as exc:
        raise InputError(f"could not read jobs file {filepath}: {exc.strerror}") from None

    return [
        line.strip()
        for line in raw.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def get_default_jobs() -> list[str]:
    """Default job briefs for testing."""
    return [
        "Job 1: Need 10 blog posts (800 words each) on fitness. Budget $150. Deadline 7 days.",
        "Job 2: Clean a messy Excel sheet with 5,000 rows, remove duplicates, fix formatting. "
        "Budget $40. Deadline 2 days.",
        "Job 3: Build a 1-page landing page for my bakery. Budget $60. Deadline 5 days.",
    ]


def build_profile(args: argparse.Namespace) -> Profile:
    """Build profile from CLI arguments."""
    return Profile(
        skills=args.skills,
        services=args.services,
        hours_per_week=args.hours,
        min_hourly_rate=args.rate,
        tone="simple, clear, professional English",
    )


def collect_briefs(args: argparse.Namespace) -> list[str]:
    """Combine --jobs and --jobs-file, or fall back to the demo briefs.

    An empty files is treated as an error when a source was named explicitly:
    silently running three demo briefs would look like the user's file was used.
    """
    briefs = [brief for brief in (args.jobs or []) if brief.strip()]
    if args.jobs_file:
        briefs.extend(load_jobs_from_file(args.jobs_file))
    if briefs:
        return briefs
    if args.jobs or args.jobs_file:
        raise InputError(
            "no job briefs found: the supplied file or arguments contain no usable lines"
        )
    print("Using default job briefs (override with --jobs or --jobs-file)")
    return get_default_jobs()


def write_output(filepath: str, results: dict, force: bool) -> None:
    """Write results atomically, refusing to clobber an existing report by default."""
    path = Path(filepath)
    if path.exists() and not force:
        raise InputError(f"{filepath} already exists; pass --force to overwrite it")
    payload = json.dumps(results, indent=2, default=str) + "\n"
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(payload, encoding="utf-8")
        temporary.replace(path)
    except OSError as exc:
        temporary.unlink(missing_ok=True)
        raise InputError(f"could not write {filepath}: {exc.strerror}") from None


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        job_briefs = collect_briefs(args)
        profile = build_profile(args)
        mode = Mode.FULL_SIMULATION if args.mode == "simulation" else Mode.REAL
        agency = FreelancerAgency(profile, mode)
        agency.add_job_briefs(job_briefs)
        try:
            results = agency.run_full_workflow()
        except KeyboardInterrupt:
            print("\nInterrupted - nothing was written.", file=sys.stderr)
            return 130
        if args.output:
            write_output(args.output, results, args.force)
            print(f"\nResults saved to {args.output}")
    except InputError as exc:
        parser.error(str(exc))

    return 0


if __name__ == "__main__":
    sys.exit(main())
