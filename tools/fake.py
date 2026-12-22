"""A fake read-only tool with canned data, used to learn tool calling."""

SERVICES = {
    "payments": {"status": "degraded", "ready": "0/1", "last_error": "OOMKilled"},
    "cart": {"status": "healthy", "ready": "1/1", "last_error": None},
    "auth": {"status": "healthy", "ready": "1/1", "last_error": None},
}

GET_FAKE_SERVICE_STATUS_SCHEMA = {
    "type": "function",
    "function": {
        "name": "get_fake_service_status",
        "description": (
            "Get the current status, ready replicas and last error of one service. "
            "Read-only."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Service name, for example 'cart'.",
                }
            },
            "required": ["name"],
        },
    },
}


def get_fake_service_status(name: str) -> dict:
    if name not in SERVICES:
        return {
            "error": f"unknown service '{name}'",
            "known_services": list(SERVICES),
        }
    return {"service": name, **SERVICES[name]}