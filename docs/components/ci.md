# Tests and CI

**Files:** `.github/workflows/ci.yml`, `.github/workflows/smoke.yml`, `pytest.ini`, `.coveragerc`, `requirements.lock`, `tests/test_smoke.py`, `monitoring/tests/`

## What runs when

| Workflow | When | Checks |
|---|---|---|
| CI | Every push and pull request | Lint, offline tests, coverage gate, alert rules, freeze check |
| Smoke | Mondays, by hand, and when cluster files change | A real kind cluster: manifests, RBAC matrix, 7 tools, 2 faults |

| Command | What it does |
|---|---|
| `make test` | Offline tests, no cluster and no LLM |
| `make coverage` | The same with the gate: safety code 95%, project 80% |
| `make alerts-check` | Checks and tests the alert rules, needs Docker |
| `make smoke` | Tests on your running cluster. Breaks and repairs two services |
| `make lock` | Rebuilds `requirements.lock` after a change in `requirements.txt` |

## Key code

- `addopts = -m "not cluster"` in `pytest.ini` keeps tests that need a cluster out of normal runs.
- The empty `cluster` and `clock` fixtures in `tests/test_smoke.py` replace the fakes from `conftest.py`.
- `fault()` in the same file always repairs the shop, also after a failed check.
- The workflow reads the kubectl version from `.devcontainer/setup.sh`, so there is one source.

## Failure modes

| Problem | What to do |
|---|---|
| Coverage below the gate | `make coverage` lists the lines that never ran |
| `make freeze-check` fails | A file of the evaluated agent changed, see ADR 0055 |
| Hash mismatch during install | Do not skip it. Find out why the package changed, then run `make lock` |
| Smoke test fails without a change here | Download the `smoke-logs` artifact. A tool or image probably changed |
| No smoke runs for weeks | GitHub pauses schedules after 60 days without activity. Enable it in the Actions tab |

## Limits

- CI never calls the LLM, so it does not measure the agent.
- The smoke test does not cover Prometheus, metrics-server or Telegram.
