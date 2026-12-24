"""The diagnosis contract: its shape, its validation and its safe default."""
import json

# Generic actions matching the planned write tools, plus two that change nothing.
ACTION_TYPES = [
    "set_resources",
    "rollout_undo",
    "rollout_restart",
    "scale",
    "escalate",
    "none",
]

# Deliberately broad, so the list does not hint at specific faults.
ROOT_CAUSE_CATEGORIES = [
    "configuration",
    "resources",
    "release",
    "application",
    "dependency",
    "infrastructure",
    "none",
    "unknown",
]

CONFIDENCE_LEVELS = ["high", "medium", "low"]

MIN_EVIDENCE = 3
MAX_EVIDENCE = 5

DIAGNOSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "evidence": {
            "type": "array",
            "description": (
                f"{MIN_EVIDENCE} to {MAX_EVIDENCE} short facts seen in tool results."
            ),
            "items": {
                "type": "object",
                "properties": {
                    "tool": {
                        "type": "string",
                        "description": "Name of the tool that returned this fact.",
                    },
                    "fact": {
                        "type": "string",
                        "description": "One observed fact, not an opinion.",
                    },
                },
                "required": ["tool", "fact"],
            },
        },
        "fault_found": {
            "type": "boolean",
            "description": "False if the evidence shows no current fault.",
        },
        "service": {
            "type": "string",
            "description": "The affected service, or 'none'.",
        },
        "affected_replicas": {
            "type": "integer",
            "description": "Number of unhealthy replicas. Omit if not known.",
        },
        "symptom": {
            "type": "string",
            "description": "What is visibly wrong, in one sentence.",
        },
        "root_cause": {
            "type": "string",
            "description": "Why it is happening, in one or two sentences.",
        },
        "root_cause_category": {
            "type": "string",
            "enum": ROOT_CAUSE_CATEGORIES,
        },
        "confidence": {
            "type": "string",
            "enum": CONFIDENCE_LEVELS,
            "description": "How well the evidence supports the root cause.",
        },
        "recommended_action_type": {
            "type": "string",
            "enum": ACTION_TYPES,
            "description": (
                "The type of action only, never numeric values. "
                "Must be 'escalate' if confidence is low. "
                "Use 'none' only if no fault was found."
            ),
        },
        "escalation_reason": {
            "type": "string",
            "description": (
                "If escalating: exactly what information or authority is missing. "
                "Otherwise an empty string."
            ),
        },
    },
    "required": [
        "evidence",
        "fault_found",
        "service",
        "symptom",
        "root_cause",
        "root_cause_category",
        "confidence",
        "recommended_action_type",
        "escalation_reason",
    ],
}

SUBMIT_SCHEMA = {
    "type": "function",
    "function": {
        "name": "submit_diagnosis",
        "description": "Submit the final diagnosis. This ends the investigation.",
        "parameters": DIAGNOSIS_SCHEMA,
    },
}

PYTHON_TYPES = {
    "array": list,
    "boolean": bool,
    "integer": int,
    "object": dict,
    "string": str,
}


def check_fields(data: dict) -> list:
    """Check that fields exist and have an allowed type and value."""
    problems = [
        f"missing field '{field}'"
        for field in DIAGNOSIS_SCHEMA["required"]
        if field not in data
    ]
    for field, value in data.items():
        rules = DIAGNOSIS_SCHEMA["properties"].get(field)
        if rules is None:
            problems.append(f"unknown field '{field}'")
        elif type(value) is not PYTHON_TYPES[rules["type"]]:
            problems.append(f"'{field}' must be of type {rules['type']}")
        elif "enum" in rules and value not in rules["enum"]:
            problems.append(f"'{field}' must be one of {rules['enum']}")
    return problems


def check_evidence(evidence: list, seen_tools: set) -> list:
    """Check the evidence count, and that every cited tool was really used."""
    problems = []
    if not MIN_EVIDENCE <= len(evidence) <= MAX_EVIDENCE:
        problems.append(f"give {MIN_EVIDENCE} to {MAX_EVIDENCE} evidence items")
    for item in evidence:
        if not isinstance(item, dict) or not item.get("fact"):
            problems.append("each evidence item needs a tool and a fact")
        elif item.get("tool") not in seen_tools:
            problems.append(f"no result seen from tool '{item.get('tool')}'")
    return problems


def check_logic(data: dict) -> list:
    """Check that the fields do not contradict each other."""
    problems = []
    action = data["recommended_action_type"]
    for field in ("service", "symptom", "root_cause"):
        if not data[field].strip():
            problems.append(f"'{field}' must not be empty")
    if data["confidence"] == "low" and action != "escalate":
        problems.append("low confidence requires action 'escalate'")
    if data["fault_found"] and action == "none":
        problems.append("a fault was found, so action cannot be 'none'")
    if not data["fault_found"] and action not in ("none", "escalate"):
        problems.append("no fault was found, so action must be 'none' or 'escalate'")
    if action == "escalate" and not data["escalation_reason"].strip():
        problems.append("escalating requires an escalation_reason")
    return problems


def parse_diagnosis(arguments: str, seen_tools: set) -> tuple:
    """Turn the model's JSON text into (diagnosis, problems)."""
    try:
        data = json.loads(arguments)
    except ValueError:
        return None, ["the arguments are not valid JSON"]
    if not isinstance(data, dict):
        return None, ["the diagnosis must be a JSON object"]
    data = {field: value for field, value in data.items() if value is not None}
    problems = check_fields(data)
    if not problems:
        problems = check_evidence(data["evidence"], seen_tools) + check_logic(data)
    return data, problems


def safe_escalation(reason: str) -> dict:
    """The fail-safe answer when the agent gives no valid diagnosis."""
    return {
        "evidence": [],
        "fault_found": True,
        "service": "unknown",
        "symptom": "The investigation did not finish.",
        "root_cause": "Unknown: no valid diagnosis was produced.",
        "root_cause_category": "unknown",
        "confidence": "low",
        "recommended_action_type": "escalate",
        "escalation_reason": f"A human must investigate. Agent status: {reason}",
    }