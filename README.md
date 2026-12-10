# Freelancer Agency

Freelancer Agency helps a freelancer decide which briefs to pursue, draft a proposal, and estimate what the work would pay. Eight rule-based Python agents share one job record as it moves from a brief to a decision. You can rehearse the full lifecycle in simulation or prepare proposals and client messages for work you manage yourself.

It runs offline on the Python standard library. **It does not contact clients, send messages, process payments, or make any network request.** It has no API keys and no credentials to leak.

Clone the repository and run the commands below from its root.

```bash
git clone https://github.com/tabishsyed777/tabz-freelancer-agent-.git
cd tabz-freelancer-agent-
```

## Try the default briefs

With Python 3.9 or newer, run either command directly from the source directory.

```bash
python -m freelancer_agency --mode simulation --output simulation.json
python -m freelancer_agency --mode real --output real.json
```

Both runs consider the same three briefs. The blog package receives a no-go decision. In simulation, the Excel cleanup wins directly at $40 for 2.5 hours, and the bakery landing page wins at a negotiated $51 for 5 hours.

| Mode | What you get | Completed jobs | Logged hours | Income |
| --- | --- | ---: | ---: | ---: |
| Simulation | Client responses, task plans, sample deliveries, QA, and simulated earnings | 2 | 7.5 | $91 |
| Real | Proposals and a playbook for your own client conversations | 0 | 0 | $0 |

The simulation’s average rate is $91 ÷ 7.5 hours, or **$12.13/hour**. Real mode ends after proposal preparation and playbook generation. You send the messages, confirm acceptance, and track actual work and payment outside the tool.

## Safety guardrails

These are enforced in code and covered by `tests/test_phase9_safety.py`:

| Guardrail | Behaviour |
| --- | --- |
| Scam briefs are refused | A brief matching a scam indicator (upfront payment, SSN, bank details, off-platform chat, wire transfer, and similar) is rejected by the CEO no matter how good the numbers look, and no proposal is written. The reason names the indicators found. |
| Nothing is sent | No network module is imported anywhere in the package. Real mode prints drafts; it never transmits them. |
| No invented credentials | Proposals never claim experience, niches, clients, tooling or businesses the profile and brief do not support. The landing-page deliverable ships labelled placeholders instead of a made-up company story. |
| Deliverables match the order | Post counts, word counts, row counts and logged hours are derived from the brief. A 5 × 1,000-word order yields five 1,000-word files; a 100,000-row brief is not reported as 4,200 rows. |
| QA checks the brief | The reviewer compares the delivery with what was ordered and fails on any mismatch. It no longer passes a delivery just for mentioning its own template words. |
| Duplicates are skipped | Submitting the same brief twice creates one job, one proposal and one payable row. |
| Nothing is billed unearned | A job only counts as income when it was approved or paid. If the client accepts work that fails QA, the outcome is reported as `ACCEPTED_QA_FAILED` and nothing is billed. |
| Brief text stays out of client copy | Job text is untrusted input: it is parsed into numbers and never spliced into a proposal or into generated HTML. |
| Files are safe to touch | `--output` refuses to overwrite an existing file without `--force`, writes atomically, and an empty `--jobs-file` is an error rather than a silent run of the demo briefs. |

## Bring your own briefs

```bash
python -m freelancer_agency --mode real \
  --jobs 'Clean an Excel sheet with 5,000 rows. Budget $1,500.50. Deadline 5 days.' \
  --hours 20 --rate 15 --skills Excel Python --services 'Excel data cleaning' \
  --output proposals.json
```

In Bash or Zsh, single quotes keep dollar amounts literal. For a batch, put one brief per line in a UTF-8 text file and pass `--jobs-file jobs.txt`. Empty lines and lines beginning with `#` are skipped. Write the budget with a currency symbol or code (`$1,500.50`, `80 USD`, `Rs 5000`) and the deadline as a number of days, weeks or hours. A bare number is not treated as money, so `5,000 rows` can never become a budget. A missing budget becomes zero and a missing deadline defaults to seven days.

| Option | Meaning and default |
| --- | --- |
| `--mode` | `simulation` (default) or `real` |
| `--jobs` | One or more quoted briefs. With no briefs and no `--jobs-file`, the CLI uses the three built-in examples. |
| `--jobs-file` | Append briefs from a text file after any supplied with `--jobs`. An empty file is an error, not a fallback. |
| `--hours`, `--rate` | Weekly availability and minimum hourly rate. Defaults are 15 hours and $8/hour. Must be positive. |
| `--skills` | Replace the default profile skills of Python, basic web development, content writing, data entry, and Excel. |
| `--services` | Replace the default services of blog writing, Excel data cleaning, and simple landing pages. |
| `--output` | Write the run to a JSON file. Refuses to replace an existing file unless `--force` is passed. |
| `--force` | Allow `--output` to overwrite. |
| `--help` | Show usage and examples. |

Invalid input exits with status 2 and a one-line message; there is no traceback. Interrupting a run with Ctrl+C exits 130 and writes nothing.

## How a brief becomes a report

| Agent | Responsibility |
| --- | --- |
| CEO | Sets the weekly goal from available hours and the rate floor, then makes a go/no-go decision. Any scam flag is an automatic no-go; then effective rate, burnout risk and risk score are checked. |
| Job Scout | Scores fit, pay, and risk, estimates hours and effective rate, and lists the concerns found, including scam indicators, a suspicious six-figure budget, and pay far above the profile's rate. |
| Proposal Writer | Drafts a scope, price, timeline, and two clarifying questions for each job selected for a proposal. The price is the budget stated in the brief; no other figure is invented. |
| Manager | Breaks accepted simulated work into tasks with hour estimates, spread across the brief's deadline window. Every task lands after the previous one and inside the deadline, even for a one-day job. |
| Delivery | Generates sample work sized to the brief: spreadsheet cleanup at the stated row count, a labelled landing-page template, and the requested number of articles at the requested length. |
| QA Reviewer | Compares the delivery with the brief and allows up to two revision rounds. A wrong count, wrong length or missing element fails review. |
| Finance | Records simulated hours and payment for completed work, including the agreed price on a negotiated win. |
| Director | Aggregates billable jobs, hours, income, and effective rate into a weekly review and projection. |

The orchestrator makes the distinction between **a proposal worth sending** and **a client accepting it**. Real mode returns a playbook at the first point, covering kickoff, follow-ups, negotiation, scope changes, revisions, payment reminders, and disputes. Simulation chooses a client response before scheduling work. A no-reply lead contributes zero delivery hours and zero revenue. Responses and sample deliverables come from local rules and templates.

### Reading the JSON export

| Fields | Contents |
| --- | --- |
| `weekly_goal`, `scores`, `decisions`, `proposals` | The target for the week and the reasoning and draft proposal for each applicable brief. |
| `client_outcomes` | Simulation returns a list of outcomes by job ID (`WON_DIRECT`, `WON_NEGOTIATED`, `NO_REPLY`, `ACCEPTED_QA_FAILED`, `NO-GO`). Real mode returns a playbook keyed by job ID. |
| `task_plans`, `delivery_qa` | Tasks, delivery excerpts, logged hours, and QA results for accepted simulated jobs. Both lists are empty in real mode. |
| `finance` | Per-job accounting and weekly totals, containing only billable jobs. `per_job` and `weekly_total` always reconcile. Use `finance.weekly_total.income` for the sum of recorded payments in the run. |
| `weekly_report`, `next_actions` | Totals, review notes, a monthly projection, and suggested follow-up actions. The projection is an estimate. |

## Source file guide

| Path | What lives here |
| --- | --- |
| `README.md` | Setup, usage, guardrails, architecture, and test results. |
| `LICENSE` | MIT license in the public repository, copyright Tabish Syed. |
| `pyproject.toml` | Package metadata, Python requirement, setuptools build backend, CLI entry point, development dependencies, and tool configuration. |
| `freelancer_agency/__init__.py` | Declares the application package. |
| `freelancer_agency/__main__.py` | Routes `python -m freelancer_agency` to the CLI. |
| `freelancer_agency/cli.py` | Parses and validates arguments, reads briefs, runs the workflow, writes the JSON export. |
| `freelancer_agency/models.py` | Defines job and profile dataclasses, status and risk enums, brief parsing, dedupe keys, and records for scoring, delivery, QA, finance, and reporting. |
| `freelancer_agency/agents.py` | Implements the eight agents, the shared brief parser and job classifier, the scam rules, and the real-mode client playbook. |
| `freelancer_agency/orchestrator.py` | Assigns job IDs, skips duplicate briefs, coordinates both modes, selects simulated outcomes, and assembles reports. |
| `examples/simulation.json`, `examples/real.json` | Default CLI exports showing simulated earnings and real-mode zero actuals. |
| `tests/__init__.py` | Defines the shared project root used by the tests. The nine test modules are listed below. |
| `TEST_RESULTS_SUMMARY.md` | The current test and coverage report. |

### Using the package from Python

```python
from freelancer_agency.orchestrator import run_real_mode

report = run_real_mode(["Clean Excel data. Budget $75. Deadline 3 days."])
for proposal in report["proposals"]:
    print(proposal)
```

Use `run_simulation(briefs)` for the full simulated lifecycle. Both helpers accept an optional `Profile`, print the workflow, and return a dictionary. For multiple batches, instantiate `FreelancerAgency`, call `add_job_briefs()` for each batch, then call `run_full_workflow()`.

## Installation and build

The package is distributed as `freelancer-agency` (version `1.0.0`). Setuptools discovers the `freelancer_agency` package and installs the `freelancer-agency` command, which calls `freelancer_agency.cli:main`. For an editable development install on macOS or Linux:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
freelancer-agency --help
```

In Windows PowerShell, activate the environment with `.\.venv\Scripts\Activate.ps1`. For application use alone, install with `python -m pip install .`. To build a distributable wheel from the source directory:

```bash
python -m pip wheel --no-deps --wheel-dir dist .
```

## Tests and verification

**178 passed, 0 failed** on Python **3.11.2** on December 10, 2026, with 94% statement coverage and `ruff` and `black` clean. Run of record:

```console
$ python -m pytest -q
178 passed in 2.41s

$ python -m ruff check .
All checks passed!

$ python -m black --check .
15 files would be left unchanged.
```

| File under `tests/` | Cases | What it checks |
| --- | ---: | --- |
| `test_phase1_setup.py` | 5 | Package layout, imports, CLI help, compilation, and runtime dependencies |
| `test_phase2_agents.py` | 43 | Individual agents: scam gate, scoring, budget awareness, proposals, planning, brief-accurate delivery, QA mismatches, finance |
| `test_phase3_playbook.py` | 9 | Client scenarios, message templates, negotiation floor on the real code path, follow-ups |
| `test_phase4_orchestrator.py` | 12 | Workflow coordination, deterministic outcomes, accounting after acceptance, unique IDs across batches, no network imports (AST scan) |
| `test_phase5_cli.py` | 41 | Arguments, validation, job files, encoding and error handling, dedupe, JSON export, `--force`, Ctrl+C, and in-process unit tests for the reader and writer |
| `test_phase6_edge_cases.py` | 10 | Duplicate and risky briefs, rejected batches, profile inputs, Unicode, portability, no secrets |
| `test_phase7_quality.py` | 5 | Proposal wording, delivery checks, and client-facing message quality |
| `test_phase8_regression.py` | 23 | End-to-end behaviour, rate boundaries, revisions, and budget parsing including `$1,500.50` |
| `test_phase9_safety.py` | 30 | The guardrails table above: scam gate, no invented claims, brief-accurate delivery, QA mismatches, injection, dedupe, billing, sockets, scheduling |

Reproduce the suite or generate a coverage report after installing the development dependencies:

```bash
python -m pytest -q
python -m pytest --cov=freelancer_agency --cov-report=term-missing
python -m ruff check .
python -m black --check .
```

The tests are hermetic: they use temporary directories, make no network calls, and never touch a real file path.
