# ADR 0002: Devcontainer with Docker-in-Docker and pinned tools
Status: Accepted | Date: 2026-12-22

## Context
The demo must work on any day, and k3d needs a Docker engine.

## Decision
Define the environment with the Dev Container specification, use Docker-in-Docker, and install
pinned CLI tools with checksum verification.

## Alternatives considered
- Default Codespaces image: its tools and versions are outside our control.
- Docker-outside-of-Docker: shares the host engine, giving less isolation.
- Third-party features for every tool: shorter, but harder to inspect and explain.

## Consequences
Good: a new codespace passes the same checks every time.
Bad: slower first build, privileged container, and pins need manual updates.
