# Interview prep

## Phase 0: Setup
**Why a devcontainer?** The environment is code: reviewed, versioned and rebuilt from Git. I
proved it by building a second codespace and running the same checks.

**Why does k3d need Docker-in-Docker?** k3d runs each Kubernetes node as a Docker container.

**How do you handle secrets?** Repo-level Codespaces secrets, read as environment variables.
Nothing is in Git, and my check command prints names only.

**What if a key leaks?** Revoke it first, then replace it and check usage. Deleting the commit
is not enough.

**Why two LLM providers?** Free limits are tight. A shared API format makes fallback a config
change.

**Why polling?** It needs no public endpoint. With a stable URL in production, I would
consider webhooks.

**Tell me about a problem you debugged.** The cloud editor hung while the machine was healthy.
The network tab showed one hostname failing to resolve, so I changed DNS instead of rebuilding.

**Tell me about a mistake.** I deleted an environment after a failed push and lost a commit. I
now verify the remote first, and create the replacement before removing the original.
