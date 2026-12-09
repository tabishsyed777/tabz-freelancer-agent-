"""Command-line interface for the Freelancer Agency."""
import sys
import argparse
from typing import List, Optional

from .orchestrator import (
    FreelancerAgency, Mode, create_default_profile, run_simulation, run_real_mode
)
from .models import Profile


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Freelancer Agency - Multi-agent freelance job management system",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Run full simulation with default jobs
  python -m freelancer_agency
  
  # Run with custom job briefs
  python -m freelancer_agency --jobs "Job 1: Clean Excel, 5000 rows, $40, 2 days" "Job 2: Landing page, $60, 5 days"
  
  # Run in real mode (proposals + playbook only)
  python -m freelancer_agency --mode real --jobs "Your job brief here"
  
  # Load jobs from file (one per line)
  python -m freelancer_agency --jobs-file jobs.txt
        """
    )
    
    parser.add_argument(
        "--mode", 
        choices=["simulation", "real"], 
        default="simulation",
        help="Run mode: simulation (full lifecycle) or real (proposals + playbook)"
    )
    
    parser.add_argument(
        "--jobs", 
        nargs="+", 
        help="Job briefs as command-line arguments"
    )
    
    parser.add_argument(
        "--jobs-file", 
        help="Path to file with job briefs (one per line)"
    )
    
    parser.add_argument(
        "--hours", 
        type=int, 
        default=15,
        help="Hours per week available"
    )
    
    parser.add_argument(
        "--rate", 
        type=float, 
        default=8.0,
        help="Minimum hourly rate"
    )
    
    parser.add_argument(
        "--skills", 
        nargs="+", 
        default=["Python", "basic web development", "content writing", "data entry", "Excel"],
        help="Your skills"
    )
    
    parser.add_argument(
        "--services", 
        nargs="+", 
        default=["blog writing", "Excel data cleaning", "simple landing pages"],
        help="Services you offer"
    )
    
    parser.add_argument(
        "--output", 
        help="Output results to JSON file"
    )
    
    return parser.parse_args()


def load_jobs_from_file(filepath: str) -> List[str]:
    """Load job briefs from a text file."""
    with open(filepath, 'r') as f:
        lines = [line.strip() for line in f if line.strip() and not line.startswith('#')]
    return lines


def get_default_jobs() -> List[str]:
    """Default job briefs for testing."""
    return [
        "Job 1: Need 10 blog posts (800 words each) on fitness. Budget $150. Deadline 7 days.",
        "Job 2: Clean a messy Excel sheet with 5,000 rows, remove duplicates, fix formatting. Budget $40. Deadline 2 days.",
        "Job 3: Build a 1-page landing page for my bakery. Budget $60. Deadline 5 days."
    ]


def build_profile(args: argparse.Namespace) -> Profile:
    """Build profile from CLI arguments."""
    return Profile(
        skills=args.skills,
        services=args.services,
        hours_per_week=args.hours,
        min_hourly_rate=args.rate,
        tone="simple, clear, professional English"
    )


def main():
    args = parse_args()
    
    # Collect job briefs
    job_briefs = []
    if args.jobs:
        job_briefs.extend(args.jobs)
    if args.jobs_file:
        job_briefs.extend(load_jobs_from_file(args.jobs_file))
    if not job_briefs:
        job_briefs = get_default_jobs()
        print("Using default job briefs (override with --jobs or --jobs-file)")
    
    # Build profile
    profile = build_profile(args)
    
    # Run agency
    mode = Mode.FULL_SIMULATION if args.mode == "simulation" else Mode.REAL
    agency = FreelancerAgency(profile, mode)
    agency.add_job_briefs(job_briefs)
    results = agency.run_full_workflow()
    
    # Save output if requested
    if args.output:
        import json
        with open(args.output, 'w') as f:
            json.dump(results, f, indent=2, default=str)
        print(f"\nResults saved to {args.output}")
    
    return 0


if __name__ == "__main__":
    sys.exit(main())