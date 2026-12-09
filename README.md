# Freelancer Agency

Freelancer Agency helps a freelancer decide which briefs to pursue, draft a proposal, and estimate what the work would pay. Eight rule-based Python agents share one job record as it moves from a brief to a decision. You can rehearse the full lifecycle in simulation or prepare proposals and client messages for work you manage yourself.

**Source availability.** The public repository at commit `a7ef442` contains the README and MIT license. The file guide, commands, and test results below describe the reviewed source distribution. To run the examples, start in the directory containing `pyproject.toml`, `freelancer_agency/`, and `tests/`.

## Try the default briefs

With Python 3.9 or newer, run either command directly from the source directory. The application uses the Python standard library and runs offline.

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

## Bring your own briefs

```bash
python -m freelancer_agency --mode real \
  --jobs 'Clean an Excel sheet with 5,000 rows. Budget $1,500.50. Deadline 5 days.' \
  --hours 20 --rate 15 --skills Excel Python --services 'Excel data cleaning' \
  --output proposals.json
```

In Bash or Zsh, single quotes keep dollar amounts literal. For a batch, put one brief per line in a UTF-8 text file and pass `--jobs-file jobs.txt`. Empty lines and lines beginning with `#` are skipped. Include the total budget as the first dollar amount and write the deadline as a number of days. A missing budget becomes zero and a missing deadline defaults to seven days.

| Option | Meaning and default |
| --- | --- |
| `--mode` | `simulation` (default) or `real` |
| `--jobs` | One or more quoted briefs. With no briefs, the CLI uses the three built-in examples. |
| `--jobs-file` | Append briefs from a text file after any supplied with `--jobs`. |
| `--hours`, `--rate` | Weekly availability and minimum hourly rate. Defaults are 15 hours and $8/hour. |
| `--skills` | Replace the default profile skills of Python, basic web development, content writing, data entry, and Excel. |
| `--services` | Replace the default services of blog writing, Excel data cleaning, and simple landing pages. |
| `--output` | Write the run to a JSON file. An existing file at that path is overwritten. |
| `--help` | Show usage and examples. |

## How a brief becomes a report

| Agent | Responsibility |
| --- | --- |
| CEO | Sets the weekly goal from available hours and the rate floor, then makes a go/no-go decision using the Scout’s assessment. |
| Job Scout | Scores fit, pay, and risk. Estimates hours and effective rate, and flags concerns such as requests to pay upfront. |
| Proposal Writer | Drafts a scope, price, timeline, and clarifying questions for each job selected for a proposal. |
| Manager | Breaks accepted simulated work into tasks with hour estimates and deadlines. |
| Delivery | Generates sample work for supported briefs, including spreadsheet cleanup, landing pages, and articles. |
| QA Reviewer | Checks the sample against the brief and allows up to two revision rounds. |
| Finance | Records simulated hours and payment for completed work, including the agreed price on a negotiated win. |
| Director | Aggregates jobs, hours, income, and effective rate into a weekly review and projection. |

The orchestrator makes the distinction between **a proposal worth sending** and **a client accepting it**. Real mode returns a playbook at the first point, covering kickoff, follow-ups, negotiation, scope changes, revisions, payment reminders, and disputes. Simulation chooses a client response before scheduling work. A no-reply lead contributes zero delivery hours and zero revenue. Responses and sample deliverables come from local rules and templates. The tool does not contact clients, process payments, or require a model API key.

### Reading the JSON export

| Fields | Contents |
| --- | --- |
| `weekly_goal`, `scores`, `decisions`, `proposals` | The target for the week and the reasoning and draft proposal for each applicable brief. |
| `client_outcomes` | Simulation returns a list of outcomes by job ID. Real mode returns a playbook keyed by job ID. |
| `task_plans`, `delivery_qa` | Tasks, delivery excerpts, logged hours, and QA results for accepted simulated jobs. Both lists are empty in real mode. |
| `finance` | Per-job accounting and weekly totals. Use `finance.weekly_total.income` for the sum of recorded payments in the run. |
| `weekly_report`, `next_actions` | Totals, review notes, a monthly projection, and suggested follow-up actions. The projection is an estimate. |

## Source file guide

| Path | What lives here |
| --- | --- |
| `README.md` | Setup, usage, architecture, and test results. |
| `LICENSE` | MIT license in the public repository, copyright Tabish Syed. |
| `pyproject.toml` | Package metadata, Python requirement, setuptools build backend, CLI entry point, development dependencies, and tool configuration. |
| `freelancer_agency/__init__.py` | Declares the application package. |
| `freelancer_agency/__main__.py` | Routes `python -m freelancer_agency` to the CLI. |
| `freelancer_agency/cli.py` | Parses arguments, loads default or supplied briefs, constructs the profile, runs the workflow, and exports JSON. |
| `freelancer_agency/models.py` | Defines job and profile dataclasses, status and risk enums, brief parsing, and records for scoring, delivery, QA, finance, and reporting. |
| `freelancer_agency/agents.py` | Implements the eight agents, their rules and templates, and the real-mode client playbook. |
| `freelancer_agency/orchestrator.py` | Assigns job IDs across batches, coordinates both modes, selects simulated outcomes, and assembles reports. |
| `freelancer_agency/*.py,cover` | Six generated coverage annotations, one for each Python module. Edit the corresponding `.py` file when changing behavior. |
| `tests/__init__.py` | Defines the shared project root used by the tests. The eight test modules are listed below. |
| `TEST_RESULTS_SUMMARY.md` | Historical report from the earlier 108-test suite, including its coverage breakdown. |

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

**121 passed, 0 failed** on Python **3.12.14** on December 9, 2026. This was a local run against the reviewed source, including both CLI modes. The historical report’s 90% coverage figure applies to its earlier 108-test run.

| File under `tests/` | Cases | What it checks |
| --- | ---: | --- |
| `test_phase1_setup.py` | 5 | Package layout, imports, CLI help, compilation, and runtime dependencies |
| `test_phase2_agents.py` | 40 | Individual agent decisions, scoring, proposals, planning, delivery, QA, and finance |
| `test_phase3_playbook.py` | 8 | Client scenarios, message templates, negotiation, and follow-ups |
| `test_phase4_orchestrator.py` | 12 | Workflow coordination, deterministic outcomes, accounting after acceptance, and unique IDs across batches |
| `test_phase5_cli.py` | 19 | Arguments, job files, JSON exports, and real-mode zero actuals |
| `test_phase6_edge_cases.py` | 9 | Duplicate and risky briefs, rejected batches, profile inputs, Unicode, and path portability |
| `test_phase7_quality.py` | 5 | Proposal wording, delivery checks, and client-facing message quality |
| `test_phase8_regression.py` | 23 | End-to-end behavior, rate boundaries, revisions, and budget parsing, including `$1,500.50` |

Reproduce the suite or generate a fresh coverage report after installing the development dependencies:

```bash
python -m pytest -q
python -m pytest --cov=freelancer_agency --cov-report=term-missing
```
