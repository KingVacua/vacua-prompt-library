# AGENTS.md - KingVacua/vacua-prompt-library

## Process rules

- Work on a branch; never commit to `main`.
- Open a pull request; merge only when every job passed (green). Never merge red.
- Never weaken, skip or remove a check, a test or a required job.
- Leave other workflows, deploy workflows and branch protection alone unless the task names them.
- Add every CI cause to the knowledge notes. This repository has no `plans/knowledge/ci-causes.md` yet; add the file and record the cause there (date, title, K number, Cause, Evidence, Fix, Rule) when the first cause is found.
- No bypass, no token in argv, no force-push, no `--no-verify` in CI, no `|| true` on a check.
- Tests use fake transports only; never call a model or use a real key in a test.

## Local checks before push

- Tests: `pytest -q` (also `pytest -q tests/test_adversarial.py`).
- Prompt safety: `python prompt_guard.py check`.
- Compile every prompt: `python propel.py all`.
- Pre-push hook: `bash hooks/pre-push-audit.sh --check` (runs the same gates as CI; installs pytest if missing).

## When a job fails

- Read the failing job log and the matching entry in `docs/audits/` if one covers it.
- Reproduce locally with the commands above, fix the cause, never silence the job, then push and wait for every job to pass.

## Required checks on main

- `test` (`.github/workflows/ci.yml`) and `audit` (`.github/workflows/pre-push-audit.yml`).
