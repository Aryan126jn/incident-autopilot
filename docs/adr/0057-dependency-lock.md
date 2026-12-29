# 0057. Dependency lock with hashes

## Context

Only direct Python packages were pinned, so two installs could differ.

## Decision

People edit `requirements.txt`. `make lock` uses a pinned version of `uv` to write every exact version and hash to `requirements.lock`. The devcontainer and CI install it with `pip install --require-hashes`.

## Alternatives considered

- **`pip freeze`:** pins versions, but does not check the downloaded files.
- **Poetry or a full uv project:** good tools, but a bigger change than this project needs.

## Consequences

- A changed or replaced package file stops the install.
- After editing `requirements.txt`, run `make lock` and commit both files.
- System packages, the base image and the Docker feature are not locked by digest.
