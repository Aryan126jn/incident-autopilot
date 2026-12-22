# Component: dev environment

**What it does:** turns a fresh codespace into a ready workspace with no manual steps.

## How it works
1. devcontainer.json selects the Python 3.12 image and adds Docker-in-Docker.
2. postCreateCommand runs setup.sh once, when the container is created.
3. setup.sh removes unused LFS hooks and installs kubectl, helm, k3d and Python packages.
4. `make check-env` confirms the secrets are loaded.

## Key lines
- `set -euo pipefail`: stop on the first error, unset variable or failed pipe.
- `sha256sum -c -`: reject a download that does not match its published checksum.
- `waitFor`: asks the editor to wait for setup before connecting.
- `$${!v}` in the Makefile: Make turns $$ into $, then bash reads the variable named by v.

## Failure modes
| Symptom | Likely cause | Fix |
|---|---|---|
| Editor never loads | DNS cannot resolve github.dev hosts | Change browser DNS |
| Secret MISSING | Added after the codespace started | Stop and restart it |
| git push fails on git-lfs | Leftover hook | Run `make setup` |
| Build stops at a checksum | Bad download or wrong version | Check the pin, then rebuild |

## Likely questions
**Why not install tools by hand?** Manual steps drift and cannot be reviewed.
**Is it fully reproducible?** No. CLI tools and direct Python packages are pinned. The base
image, Docker feature and indirect packages are not.
