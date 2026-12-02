# Northstar Labs Engineering Onboarding Runbook

## Local Development Setup

Engineers run Python 3.12 or newer, Node.js 20 LTS, and Docker Desktop on company-issued laptops. All repositories use uv for Python dependency management and pnpm for frontend workspaces.

Before opening your first pull request, run make bootstrap to install git hooks, configure pre-commit linting with ruff, and seed the local PostgreSQL 16 database on port 5432.

## Code Review and Deployment

Every pull request targeting main requires at least 2 approving reviews, including one from a CODEOWNER for the modified package, plus green CI checks.

Production deployments run automatically via GitHub Actions on Mondays through Thursdays between 10:00 and 16:00 Eastern Time. Friday deployments require written VP of Engineering sign-off.

## On-Call Rotation Readiness

New engineers shadow a senior on-call responder for 2 weeks starting in week 6 and join the primary PagerDuty rotation after completing day 60.

Runbooks for each microservice live in the ops-runbooks repository under services/<name>/README.md and must be updated within 5 business days after any SEV-1 or SEV-2 postmortem.
