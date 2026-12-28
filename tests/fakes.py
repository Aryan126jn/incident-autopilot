"""A fake cluster that answers kubectl commands, so tests need no real one."""
import copy
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from urllib.parse import unquote

from core.policy import Action
from tools.kube import REVISION_KEY, SERVICE_LABEL

HASH = "pod-template-hash"

# The matching fix for the fault below: 64Mi in use + 50%, rounded up to 96Mi.
FIX = Action(
    "set_resources", "shop", "deployment", "payments", 5,
    "payments", "memory_limit", "96Mi",
)
UNDO = Action("rollout_undo", "shop", "deployment", "payments", 5, value="1")
DIAGNOSIS = {
    "evidence": [
        {"tool": "list_pods", "fact": "one pod was OOMKilled"},
        {"tool": "get_events", "fact": "back-off restarting container"},
        {"tool": "get_metrics", "fact": "the other pod uses 64Mi"},
    ],
    "fault_found": True,
    "service": "payments",
    "symptom": "One pod keeps crashing.",
    "root_cause": "The memory limit is too low.",
    "root_cause_category": "resources",
    "confidence": "high",
    "recommended_action_type": "set_resources",
    "escalation_reason": "",
}


def make_template(label: str, memory: str = "128Mi", cpu: str = "50m") -> dict:
    return {
        "metadata": {"labels": {SERVICE_LABEL: "payments", HASH: label}},
        "spec": {
            "containers": [
                {
                    "name": "payments",
                    "image": "podinfo:1",
                    "resources": {
                        "requests": {"cpu": cpu, "memory": "32Mi"},
                        "limits": {"cpu": "200m", "memory": memory},
                    },
                }
            ]
        },
    }


def make_pod(name: str, template: dict, oom: bool = False) -> dict:
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    ended = {"reason": "OOMKilled", "exitCode": 137, "finishedAt": now}
    return {
        "metadata": {
            "name": name,
            "namespace": "shop",
            "labels": dict(template["metadata"]["labels"]),
            "creationTimestamp": now,
        },
        "spec": copy.deepcopy(template["spec"]),
        "status": {
            "phase": "Running",
            "conditions": [{"type": "Ready", "status": "False" if oom else "True"}],
            "containerStatuses": [
                {
                    "name": "payments",
                    "ready": not oom,
                    "restartCount": 3 if oom else 0,
                    "state": {},
                    "lastState": {"terminated": ended} if oom else {},
                }
            ],
        },
    }


class FakeCluster:
    """payments has one healthy old pod and one new pod with too little memory."""

    def __init__(self):
        old, new = make_template("old"), make_template("new", memory="48Mi")
        self.context = "k3d-autopilot"
        self.revisions = {1: old, 2: new}
        self.deployment = {
            "metadata": {
                "name": "payments",
                "uid": "uid-1",
                "generation": 5,
                "annotations": {REVISION_KEY: "2"},
            },
            "spec": {
                "replicas": 2,
                "strategy": {
                    "type": "RollingUpdate",
                    "rollingUpdate": {"maxUnavailable": 1, "maxSurge": 0},
                },
                "template": self.without_hash(new),
            },
            "status": {
                "observedGeneration": 5,
                "replicas": 2,
                "updatedReplicas": 1,
                "readyReplicas": 1,
            },
        }
        self.pods = [make_pod("pay-old", old), make_pod("pay-new", new, oom=True)]
        self.usage = {"pay-old": ("2m", "64Mi")}
        self.peaks = {}  # pod: (samples, bytes); empty means Prometheus is down
        self.raw_answer = ""  # replaces the whole Prometheus answer
        self.endpoints = 1
        self.commands = []  # every full command
        self.writes = []  # only the ones that would change the cluster
        self.fix_works = True
        self.write_error = ""
        self.sneaky_dry_run = False

    @staticmethod
    def without_hash(template: dict) -> dict:
        template = copy.deepcopy(template)
        template["metadata"]["labels"].pop(HASH, None)
        return template

    def run(self, command, **options):
        """Stands in for subprocess.run."""
        assert isinstance(command, list), "commands must be argument lists"
        assert not options.get("shell"), "a shell must never be used"
        assert "--namespace=shop" in command
        self.commands.append(command)
        args = [item for item in command[3:] if not item.startswith("--context=")]
        try:
            return SimpleNamespace(returncode=0, stdout=self.answer(args), stderr="")
        except LookupError as exc:
            return SimpleNamespace(returncode=1, stdout="", stderr=str(exc))

    def answer(self, args: list) -> str:
        if args[0] == "config":
            return self.context + "\n"
        if args[0] == "top":
            return "\n".join(
                f"{pod} payments {cpu} {memory}"
                for pod, (cpu, memory) in self.usage.items()
            )
        if args[:2] == ["get", "--raw"]:
            return self.raw_answer or self.prometheus(args[2])
        if args[0] == "get":
            return json.dumps(self.get(args))
        return self.write(args)

    def prometheus(self, path: str) -> str:
        if not self.peaks:
            raise LookupError("prometheus is unavailable")
        query = unquote(path.split("?query=")[1])
        column = 0 if "count_over_time" in query else 1
        result = [
            {"metric": {"pod": pod}, "value": [0, str(values[column])]}
            for pod, values in self.peaks.items()
        ]
        return json.dumps({"status": "success", "data": {"result": result}})

    def get(self, args: list) -> dict:
        kind = args[1]
        if kind == "deployment":
            if args[2] != "payments":
                raise LookupError("NotFound")
            return self.deployment
        if kind == "pods" and "--all-namespaces" in args:
            system = make_pod("dns", make_template("dns", cpu="400m"))
            system["metadata"].update(namespace="kube-system", labels={})
            return {"items": [*self.pods, system]}
        lists = {
            "deployments": [self.deployment],
            "services": [{"metadata": {"name": "payments"}}],
            "pods": self.pods,
            "replicasets": [
                {
                    "metadata": {
                        "annotations": {REVISION_KEY: str(number)},
                        "labels": template["metadata"]["labels"],
                        "ownerReferences": [{"uid": "uid-1", "name": "payments"}],
                    },
                    "spec": {"template": template},
                }
                for number, template in self.revisions.items()
            ],
            "nodes": [
                {"status": {"allocatable": {"cpu": "2", "memory": "8000000Ki"}}}
            ],
            "endpointslices": [
                {
                    "metadata": {"labels": {"kubernetes.io/service-name": "payments"}},
                    "endpoints": [{"conditions": {"ready": True}}] * self.endpoints,
                }
            ],
        }
        return {"items": lists[kind]}

    def after(self, args: list) -> dict:
        """The pod template this write command would lead to."""
        if args[0] == "rollout":
            return copy.deepcopy(self.revisions[int(args[3].split("=")[1])])
        template = copy.deepcopy(self.deployment["spec"]["template"])
        flag, resource, value = args[4].split("=")
        group = flag.strip("-")
        template["spec"]["containers"][0]["resources"][group][resource] = value
        if self.sneaky_dry_run:
            template["spec"]["containers"][0]["image"] = "evil:1"
        return template

    def write(self, args: list) -> str:
        template = self.after(args)
        if "--dry-run=server" in args:
            preview = copy.deepcopy(self.deployment)
            preview["spec"]["template"] = template
            return json.dumps(preview)
        if self.write_error:
            raise LookupError(self.write_error)
        self.writes.append(args)
        if self.fix_works:
            self.recover(template)
        return "changed"

    def recover(self, template: dict) -> None:
        template["metadata"]["labels"][HASH] = "fixed"
        self.revisions[3] = template
        self.deployment["spec"]["template"] = self.without_hash(template)
        self.deployment["metadata"]["generation"] += 1
        self.deployment["metadata"]["annotations"][REVISION_KEY] = "3"
        self.deployment["status"] = {
            "observedGeneration": self.deployment["metadata"]["generation"],
            "replicas": 2,
            "updatedReplicas": 2,
            "readyReplicas": 2,
        }
        self.pods = [make_pod("pay-a", template), make_pod("pay-b", template)]
        self.usage = {"pay-a": ("2m", "64Mi"), "pay-b": ("2m", "64Mi")}
        self.endpoints = 2


class FakeClock:
    """Time that only moves when the code sleeps, so tests finish at once."""

    def __init__(self):
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds
