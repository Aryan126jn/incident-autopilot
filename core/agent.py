"""The agent loop: ask the LLM, run the tools it requests, repeat."""
import argparse
import json
import logging
from dataclasses import dataclass

from rich.console import Console

from core.config import load_config
from core.llm import LLMClient, LLMUnavailableError
from tools.registry import TOOL_SCHEMAS, run_tool

SYSTEM_PROMPT = (
    "You are a read-only incident investigator. "
    "Use the tools to get facts about the live system; never guess. "
    "Call a tool only if its result is needed for the task. "
    "When you have enough evidence, answer in at most three short sentences "
    "and quote the evidence. Use plain text only, no markdown or citation marks."
)

console = Console()


@dataclass
class AgentResult:
    status: str
    answer: str
    steps: int
    total_tokens: int
    messages: list


def trace(text: str, style: str) -> None:
    console.print(text, style=style, markup=False, highlight=False)


def run_agent(task: str, client: LLMClient, max_steps: int) -> AgentResult:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": task},
    ]
    tokens = 0
    trace(f"TASK  {task}", "bold")

    for step in range(1, max_steps + 1):
        try:
            reply = client.chat(messages, TOOL_SCHEMAS)
        except LLMUnavailableError:
            return AgentResult(
                "stopped: LLM unavailable", "", step, tokens, messages
            )
        tokens += reply.total_tokens
        trace(
            f"\nSTEP {step}/{max_steps}  {reply.provider}/{reply.model}, "
            f"{reply.total_tokens} tokens",
            "bold cyan",
        )

        message = reply.message
        if not message.tool_calls:
            answer = message.content or ""
            messages.append({"role": "assistant", "content": answer})
            trace(f"  ANSWER  {answer}", "green")
            status = "completed" if answer else "stopped: empty answer"
            return AgentResult(status, answer, step, tokens, messages)

        messages.append(
            {
                "role": "assistant",
                "content": message.content,
                "tool_calls": [
                    call.model_dump(exclude_none=True) for call in message.tool_calls
                ],
            }
        )
        for call in message.tool_calls:
            name, arguments = call.function.name, call.function.arguments
            trace(f"  MODEL ASKS  {name}({arguments})", "yellow")
            result = run_tool(name, arguments)
            trace(f"  TOOL RESULT {result}", "magenta")
            messages.append(
                {"role": "tool", "tool_call_id": call.id, "content": result}
            )

    return AgentResult("stopped: step limit", "", max_steps, tokens, messages)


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