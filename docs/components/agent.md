# Component: agent (`core/agent.py`, `tools/`)

Takes a task, lets the model request read-only tools, and returns an answer with a full trace.

## How it works
- The model asks for a tool. It never runs one itself.
- `run_tool()` checks the name against an allowlist, then runs the tool.
- The result joins the message history and the model is called again.
- The loop ends on a final answer or at the step limit.
- A repeated call is refused, and the model is told which step already ran it.

The same loop serves two agents. `make hello` uses a fake tool and answers in plain text. `make triage` uses the real tools and must finish through a validated final tool (see `triage-agent.md`).

## Commands
- `make hello`
- `make hello ARGS=--show-history`
- `make hello ARGS="--max-steps 1"`
- `GROQ_KEY=broken make hello`
