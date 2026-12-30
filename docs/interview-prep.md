# Design questions and answers

Short answers to the questions people ask about this project. The numbers come from [the results page](results/README.md).

## The project

**What problem does it solve?**
An alert says that something is wrong, not why. The agent does the first investigation and brings evidence, so a person can decide faster what to do next. Whether it is faster than a person was never measured.

**What happens when a service breaks?**
Prometheus notices a symptom and Alertmanager calls the receiver. The agent investigates with read-only tools and returns a structured diagnosis. Plain code calculates a fix, a human approves it in Telegram, code applies it and then verifies the recovery. A postmortem is written from the audit log.

**Is it production-ready?**
No. It is a tested portfolio project on a demo cluster. It would need checks with real requests, separate machines for the logins and a real workload.

**Did you build it alone?**
It was built with an AI assistant. Every step was run and tested by the author.

## The agent

**How is an agent different from an LLM?**
An LLM answers once from what it is given. An agent puts it in a loop with tools, so it can collect live facts and decide what to check next. This one stops at an answer or after 8 steps.

**Why a hand-written loop and not a framework?**
The loop is small, and control over what happens before a tool runs matters most here. The cost is maintaining things like retries. [ADR 0005](adr/0005-hand-written-agent-loop.md)

**Why seven narrow tools and not one kubectl tool?**
A general tool could read Secrets, change things or return huge output. Narrow tools are safer and use fewer tokens. The trade-off is that the agent finds only what the tools can show. [ADR 0013](adr/0013-read-only-kubectl-tools.md)

**How do you handle hallucinations?**
The answer goes through a validator. Each fact must name a tool that was used in that run, and low confidence must escalate. This reduces the risk but does not remove it, because a cited fact can still be misquoted. [ADR 0014](adr/0014-validated-submit-tool.md)

**What is prompt injection, and what protects you?**
Text in the data, such as a log line, that the model treats as an order. The prompt says that tool output is data. The real protection is that the tools cannot change anything. [ADR 0017](adr/0017-tool-output-is-untrusted.md)

**What if the LLM provider is down?**
Temporary errors are retried with growing, random waits. Then the client switches from Groq to Gemini. If both fail, the run stops cleanly and nothing changes. [ADR 0006](adr/0006-retry-and-fallback.md)

## Safety

**Why does the model not choose the memory value?**
Choosing a direction needs judgment. Calculating a value needs accuracy, and code gives the same answer every time. [ADR 0016](adr/0016-model-proposes-code-sizes.md)

**How is the value calculated?**
The highest use of a healthy replica in the last 30 minutes, plus 50%, rounded up to steps of 16Mi. For example, 62Mi becomes 93Mi and then 96Mi. It is the same idea as the Vertical Pod Autoscaler: observed use plus a margin. [ADR 0047](adr/0047-memory-sizing-from-peak.md)

**What if a human approves something dangerous?**
The policy still refuses it. Approval and policy are separate, and both must pass. [ADR 0018](adr/0018-policy-as-yaml-in-python.md)

**What does one approval cover?**
One exact action, once, for 10 minutes. It is tied to a hash of that action. [ADR 0019](adr/0019-one-write-path-with-bound-approval.md)

**What if the cluster changes between the proposal and the approval?**
The live state is read and checked again right before the write. If the Deployment changed, the fix is refused. A gap of about one second remains.

**Is the safety only Python?**
No. Kubernetes enforces three identities. The write path was started with the read-only login and without the Python checks, and Kubernetes refused. [ADR 0054](adr/0054-three-least-privilege-identities.md)

**Then why keep the policy file?**
RBAC decides who may patch a Deployment. It cannot decide which memory value is safe.

**What is still weak?**
All three login files are on one machine. Whoever controls it has all of them.

**How do you know that a fix worked?**
A finished command is not enough. The rollout, readiness, restarts and endpoints must stay good for 30 seconds. If they do not, the system stops and never tries a second change. [ADR 0022](adr/0022-verifier-criteria.md)

## Alerts and communication

**Why alert on symptoms and not on causes?**
A few symptom rules cover many faults, including unexpected ones, and they are closer to what users feel. Finding the cause is the agent's job. [ADR 0034](adr/0034-symptom-based-alerts.md)

**Why does an alert wait before it fires?**
A normal update also removes a pod for some seconds. Without the wait, updates would raise false alarms. The price is slower detection. It was the longest automatic stage in the measured incidents.

**All pods are healthy, but users get errors. Would you notice?**
Only if the Service has no reachable pod. If it sends traffic to a wrong port, no alert fires. This is the most important gap, and probes with real requests would close it.

**Why polling and not a webhook for Telegram?**
The bot has no public address, so nothing is exposed to the internet. With several copies of the bot, a webhook would be the better choice. [ADR 0026](adr/0026-telegram-polling.md)

**Why is a value without a unit refused?**
The system does not guess what a person meant. A valid custom value must also be confirmed. [ADR 0030](adr/0030-custom-value-confirmation.md)

**Why does an LLM not write the postmortem?**
It could invent a time or a cause that sounds right. Code reads the audit log and prints "unknown" when something is missing. [ADR 0042](adr/0042-postmortem-facts-from-code.md)

## Evaluation

**How do you know that it works?**
It was tested on separate sets with answers that were fixed beforehand: 8/8 known faults and 6/9 runs on held-out faults. The second number is the stronger evidence. [ADR 0048](adr/0048-evaluation-design.md)

**What did it get wrong?**
All three misses are one fault: a Service with a wrong targetPort. Every pod looked healthy, and the agent never inspected the Service.

**Did that cause damage?**
No. In two runs it suggested a memory change. The code found no pod that had been killed for memory, so it offered no fix.

**Were the held-out faults really unseen?**
The agent was frozen before they were run, and hashes prove that it did not change. The author had planned the fault types earlier, which is stated in the results.

**Why was the agent not fixed after the misses?**
Then those faults would become practice questions. A changed agent needs new held-out faults. [ADR 0049](adr/0049-evaluation-freeze.md)

**Why say "6 of 9" and not "67%"?**
A percentage hides how small the sample is. The 95% interval is 35% to 88%.

## Engineering

**What does 98% coverage of the safety code prove?**
That those lines and branches ran during tests. It shows what is untested, not that the rest is right. [ADR 0056](adr/0056-coverage-gate.md)

**How do you test an alert rule?**
With promtool and made-up numbers. The tests check that it stays silent when healthy, stays silent before the wait is over, and fires after it. [ADR 0061](adr/0061-alert-rules-are-tested.md)

**How is CI on a public repository secured?**
Read-only permissions, no secrets, and actions pinned to a full commit hash, because a tag can be moved. [ADR 0058](adr/0058-ci-design-and-security.md)

**Why kind in CI and k3d in the codespace?**
k3d is light enough for the demo machine, and kind is common in CI. Using both exposed a hidden assumption in a check. [ADR 0059](adr/0059-weekly-smoke-test-on-kind.md)

**The first smoke run is red. What happened?**
One permission check needed a metrics API that kind does not have. The permission was right and the check was wrong. The red run was kept, because finding this was its job.

**Tell me about a mistake that the design caught.**
After RBAC was added, the first real fix was refused, because one file used the read-only login. Nothing was changed. A new test for this kind of mistake then found a second file.

**What would you do next?**
Probe the services with real requests, make the agent check the Service when all pods look healthy, and test that on new held-out faults.
