"""The tools each agent can use, and the one function that runs them."""
import json

from tools import kube
from tools.fake import GET_FAKE_SERVICE_STATUS_SCHEMA, get_fake_service_status

MAX_RESULT_CHARS = 3000

SERVICE = {
    "type": "string",
    "description": "Optional service name. Omit to see all services.",
}
KIND = {"type": "string", "enum": kube.ALLOWED_KINDS}
NAME = {"type": "string", "description": "Exact resource name."}


def make_schema(
    name: str, description: str, properties: dict, required: tuple = ()
) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(required),
            },
        },
    }


# Each toolset maps a tool name to its function and its schema.
HELLO_TOOLS = {
    "get_fake_service_status": (
        get_fake_service_status,
        GET_FAKE_SERVICE_STATUS_SCHEMA,
    ),
}

TRIAGE_TOOLS = {
    "list_pods": (
        kube.list_pods,
        make_schema(
            "list_pods",
            "Overview: ready replicas per deployment, and each pod's phase, "
            "restarts, waiting reason and last exit.",
            {"service": SERVICE},
        ),
    ),
    "get_events": (
        kube.get_events,
        make_schema(
            "get_events",
            f"Warning events from the last {kube.EVENT_MINUTES} minutes, "
            "newest first, with repeats grouped.",
            {"service": SERVICE},
        ),
    ),
    "get_logs": (
        kube.get_logs,
        make_schema(
            "get_logs",
            "First and last log lines of one pod.",
            {
                "pod": {"type": "string", "description": "Exact pod name."},
                "previous": {
                    "type": "boolean",
                    "description": "True for the container before the last restart.",
                },
            },
            ("pod",),
        ),
    ),
    "describe_resource": (
        kube.describe_resource,
        make_schema(
            "describe_resource",
            "Current state and conditions of one resource, without events.",
            {"kind": KIND, "name": NAME},
            ("kind", "name"),
        ),
    ),
    "get_metrics": (
        kube.get_metrics,
        make_schema(
            "get_metrics",
            "Current CPU and memory use per pod, with its requests and limits.",
            {"service": SERVICE},
        ),
    ),
    "get_resource_yaml": (
        kube.get_resource_yaml,
        make_schema(
            "get_resource_yaml",
            "Configured spec or data of one resource.",
            {"kind": KIND, "name": NAME},
            ("kind", "name"),
        ),
    ),
    "get_rollout_history": (
        kube.get_rollout_history,
        make_schema(
            "get_rollout_history",
            "Recent revisions of a deployment and which fields changed in each.",
            {"deployment": {"type": "string", "description": "Deployment name."}},
            ("deployment",),
        ),
    ),
}


def tool_schemas(tools: dict) -> list:
    return [schema for _, schema in tools.values()]


def run_tool(tools: dict, name: str, arguments: str) -> str:
    """Run a tool the model asked for. Always returns short text, even on errors."""
    if name not in tools:
        result = {"error": f"unknown tool '{name}'"}
    else:
        function, _ = tools[name]
        try:
            result = function(**json.loads(arguments or "{}"))
        except kube.ToolError as exc:
            result = {"error": str(exc)}
        except (ValueError, TypeError) as exc:
            result = {"error": f"invalid arguments: {exc}"}
            
    # Broad on purpose: a tool bug must not crash an investigation.
        except Exception as exc:  # noqa: BLE001
            result = {"error": f"tool failed: {type(exc).__name__}"}
    text = json.dumps(result, separators=(",", ":"))
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + "[truncated]"
    return text