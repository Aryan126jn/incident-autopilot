"""The only code that changes the cluster. Never offered to the LLM."""
import json
from dataclasses import asdict, dataclass, field

from core.approval import Approval, ApprovalError, action_hash, use_approval
from core.audit import AuditLog
from core.live_state import (
    current_revision,
    get_containers,
    get_deployment,
    get_value,
    read_state,
)
from core.policy import Action, PolicyError, check_action, load_policy
from tools.access import fixer_kubectl as kubectl
from tools.kube import ToolError, flatten

# Where each field lives: (kubectl flag, group in the spec, resource).
FIELDS = {
    "memory_limit": ("--limits", "limits", "memory"),
    "cpu_request": ("--requests", "requests", "cpu"),
}


class Blocked(Exception):
    """A safety check refused the action. Nothing was changed."""


@dataclass(frozen=True)
class Execution:
    done: bool
    message: str
    before: dict = field(default_factory=dict)  # what is needed to go back


def resources_command(action: Action) -> list:
    flag, _, resource = FIELDS[action.field]
    return [
        "set",
        "resources",
        f"deployment/{action.name}",
        f"--containers={action.container}",
        f"{flag}={resource}={action.value}",
    ]


def undo_command(action: Action) -> list:
    return [
        "rollout",
        "undo",
        f"deployment/{action.name}",
        f"--to-revision={action.value}",
    ]


COMMANDS = {"set_resources": resources_command, "rollout_undo": undo_command}


def changed_paths(before: dict, after: dict) -> set:
    old, new = flatten(before), flatten(after)
    return {path for path in old.keys() | new.keys() if old.get(path) != new.get(path)}


def dry_run(action: Action, command: list, context: str, deployment: dict) -> None:
    """Let the API server check the change without saving it."""
    if action.type != "set_resources":
        kubectl(*command, context, "--dry-run=server")
        return
    output = kubectl(*command, context, "--dry-run=server", "-o", "json")
    if not output.strip():  # kubectl prints nothing when nothing would change
        raise Blocked("the deployment already has this value")
    preview = json.loads(output)["spec"]["template"]
    changed = changed_paths(deployment["spec"]["template"], preview)
    names = [item["name"] for item in get_containers(deployment)]
    _, group, resource = FIELDS[action.field]
    index = names.index(action.container)
    expected = f"spec.containers.{index}.resources.{group}.{resource}"
    if not changed:
        raise Blocked("the deployment already has this value")
    if changed != {expected}:
        raise Blocked(f"the dry run would change more than asked: {sorted(changed)}")


def snapshot_before(action: Action, deployment: dict) -> dict:
    before = {"revision": current_revision(deployment)}
    if action.type == "set_resources":
        _, group, resource = FIELDS[action.field]
        for item in get_containers(deployment):
            if item["name"] == action.container:
                before[action.field] = get_value(item, group, resource)
    return before


def execute(
    action: Action, approval: Approval | None, diagnosis: dict, audit: AuditLog
) -> Execution:
    """Run every safety check again on fresh data, then make the change."""
    details = {"action": asdict(action), "action_hash": action_hash(action)}
    try:
        use_approval(approval, action)
        policy = load_policy()
        wanted = policy["cluster_context"]
        if kubectl("config", "current-context").strip() != wanted:
            raise Blocked(f"kubectl is not pointing at the cluster {wanted}")

        deployment = get_deployment(action.name)
        state = read_state(deployment, diagnosis, action.field, policy)
        decision = check_action(action, state, policy)
        audit.record(
            "policy_decision",
            "code",
            allowed=decision.allowed,
            reasons=decision.reasons,
            **details,
        )
        if not decision.allowed:
            raise Blocked("; ".join(decision.reasons))
        if action.type not in COMMANDS:
            raise Blocked(f"no executor exists for {action.type}")

        command = COMMANDS[action.type](action)
        context = f"--context={wanted}"
        dry_run(action, command, context, deployment)
        before = snapshot_before(action, deployment)
        # Recorded before the write: no audit record means no change.
        audit.record("execution", "code", result="started", before=before, **details)
    except (ApprovalError, Blocked, PolicyError, ToolError) as exc:
        audit.record("blocked", "code", reason=str(exc), **details)
        return Execution(False, str(exc))
    # Broad on purpose: any surprise before the write must stop it.
    except Exception as exc:  # noqa: BLE001
        reason = f"unexpected problem in the safety checks: {type(exc).__name__}"
        audit.record("blocked", "code", reason=reason, **details)
        return Execution(False, reason)

    try:
        output = kubectl(*command, context).strip()
    except ToolError as exc:
        audit.record("execution", "code", result="failed", error=str(exc), **details)
        return Execution(False, f"the write failed, check the cluster: {exc}", before)
    audit.record("execution", "code", result="applied", output=output, **details)
    return Execution(True, output, before)
