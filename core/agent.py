"""The agent loop: ask the LLM, run the tools it requests, repeat."""
import argparse
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from rich.console import Console

from core.config import load_config
from core.llm import LLMClient, LLMUnavailableError
from tools.registry import HELLO_TOOLS, run_tool, tool_schemas

SYSTEM_PROMPT = (
    "You are a read-only incident investigator. "
    "Use the tools to get facts about the live system; never guess. "
    "Call a tool only if its result is needed for the task. "
    "When you have enough evidence, answer in at most three short sentences "
    "and quote the evidence. Use plain text only, no markdown or citation marks."
)
TRACE_CHARS = 400

console = Console()


@dataclass
class FinalTool:
    """A tool that ends the run. check(arguments, seen_tools) -> (answer, problems)."""

    name: str
    schema: dict
    check: Callable


@dataclass
class AgentResult:
    status: str
    answer: str | dict
    steps: int
    total_tokens: int
    messages: list
    providers: list = field(default_factory=list)


def trace(text: str, style: str) -> None:
    console.print(text, style=style, markup=False, highlight=False)


def call_key(name: str, arguments: str) -> tuple:
    """Identify a call, treating empty arguments and missing ones as the same."""
    try:
        values = json.loads(arguments or "{}")
    except ValueError:
        return name, arguments
    if isinstance(values, dict):
        values = {key: value for key, value in values.items() if value}
    return name, json.dumps(values, sort_keys=True)


def run_agent(
    task: str,
    client: LLMClient,
    max_steps: int,
    system_prompt: str = SYSTEM_PROMPT,
    tools: dict = HELLO_TOOLS,
    final_tool: FinalTool | None = None,
    on_tool_call: Callable | None = None,
) -> AgentResult:
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": task},
    ]
    offered = tool_schemas(tools)
    if final_tool:
        offered.append(final_tool.schema)
    tokens, providers = 0, []
    seen_tools, repair_used = set(), False
    done_calls = {}
    trace(f"TASK  {task}", "bold")

    def finish(status: str, step: int, answer: str | dict = "") -> AgentResult:
        return AgentResult(status, answer, step, tokens, messages, providers)

    for step in range(1, max_steps + 1):
        closing = final_tool is not None and step >= max_steps - 1
        if closing and step == max_steps - 1:
            reminder = (
                f"The step budget is nearly used up. Call {final_tool.name} now "
                "with the evidence you have."
            )
            messages.append({"role": "user", "content": reminder})
        try:
            reply = client.chat(messages, offered)
        except LLMUnavailableError:
            return finish("stopped: LLM unavailable", step)
        tokens += reply.total_tokens
        if reply.provider not in providers:
            providers.append(reply.provider)
        trace(
            f"\nSTEP {step}/{max_steps}  {reply.provider}/{reply.model}, "
            f"{reply.total_tokens} tokens",
            "bold cyan",
        )

        message = reply.message
        calls = message.tool_calls or []
        if not calls and not final_tool:
            answer = message.content or ""
            messages.append({"role": "assistant", "content": answer})
            trace(f"  ANSWER  {answer}", "green")
            status = "completed" if answer else "stopped: empty answer"
            return finish(status, step, answer)

        problems = []
        if calls:
            messages.append(
                {
                    "role": "assistant",
                    "content": message.content,
                    "tool_calls": [call.model_dump(exclude_none=True) for call in calls],
                }
            )
        else:
            text = message.content or "(empty)"
            trace(f"  PLAIN TEXT  {text[:TRACE_CHARS]}", "red")
            problems = [f"call {final_tool.name}; plain text is not accepted"]
            messages.append({"role": "assistant", "content": text})
            messages.append({"role": "user", "content": f"Rejected: {problems[0]}"})

        called = set()
        for call in calls:
            name, arguments = call.function.name, call.function.arguments
            trace(f"  MODEL ASKS  {name}({arguments})", "yellow")
            if final_tool and name == final_tool.name:
                answer, problems = final_tool.check(arguments, seen_tools)
                if not problems:
                    return finish("completed", step, answer)
                result = json.dumps({"error": "rejected", "problems": problems})
            else:
                key = call_key(name, arguments)
                if closing:
                    error = f"no investigation steps left; call {final_tool.name} now"
                    result = json.dumps({"error": error})
                elif key in done_calls:
                    error = (
                        f"already called in step {done_calls[key]}; use that result, "
                        "then try a different tool or finish"
                    )
                    result = json.dumps({"error": error})
                else:
                    done_calls[key] = step
                    result = run_tool(tools, name, arguments)
                    called.add(name)
                    if on_tool_call:
                        on_tool_call(name, arguments, result)
            trace(f"  TOOL RESULT {result[:TRACE_CHARS]}", "magenta")
            messages.append(
                {"role": "tool", "tool_call_id": call.id, "content": result}
            )
        seen_tools |= called

        if problems:
            if repair_used:
                return finish("stopped: invalid output", step)
            repair_used = True

    return finish("stopped: step limit", max_steps)


def main() -> None:
    config = load_config()
    parser = argparse.ArgumentParser(description="Run the agent on one task.")
    parser.add_argument("task")
    parser.add_argument("--max-steps", type=int, default=config["agent"]["max_steps"])
    parser.add_argument("--show-history", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(format="%(levelname)s %(message)s")
    result = run_agent(args.task, LLMClient(config), args.max_steps)
    trace(
        f"\nRESULT  {result.status} | steps: {result.steps} | "
        f"tokens: {result.total_tokens}",
        "bold",
    )
    if args.show_history:
        console.print_json(json.dumps(result.messages))


if __name__ == "__main__":
    main()