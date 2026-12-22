"""The only tools the agent can use, and the one function that runs them."""
import json

from tools.fake import GET_FAKE_SERVICE_STATUS_SCHEMA, get_fake_service_status

TOOL_SCHEMAS = [GET_FAKE_SERVICE_STATUS_SCHEMA]
TOOL_FUNCTIONS = {"get_fake_service_status": get_fake_service_status}


def run_tool(name: str, arguments: str) -> str:
    """Run a tool the model asked for. Always returns JSON text, even on errors."""
    function = TOOL_FUNCTIONS.get(name)
    if function is None:
        result = {"error": f"unknown tool '{name}'"}
    else:
        try:
            result = function(**json.loads(arguments))
        except (ValueError, TypeError) as exc:
            result = {"error": f"invalid arguments: {exc}"}
    return json.dumps(result, separators=(",", ":"))