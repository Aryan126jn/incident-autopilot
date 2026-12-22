# ADR 0001: Public repo with Codespaces as the only dev environment
Status: Accepted | Date: 2026-12-22

## Context
The laptop has about 1.5 GB of free RAM, the budget is zero, and the project is a portfolio.

## Decision
Use a public GitHub repo and run all work in 2-core Codespaces.

## Alternatives considered
- Local Docker and Kubernetes: not enough RAM.
- Cloud VM: setup effort and billing risk.
- Private repo: hides the work and has limited free Actions minutes.

## Consequences
Good: nothing heavy runs locally, and the work is visible.
Bad: needs internet, has a monthly quota, and mistakes are public.
