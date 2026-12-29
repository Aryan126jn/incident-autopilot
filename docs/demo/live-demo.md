# Live demo script

Length: about 6 minutes. First do the [pre-interview checklist](checklist.md).

## Screen
Left: codespace terminal. Right: Telegram, or hold up the phone.

## Run

| Time | Do | Say |
|---|---|---|
| 0:00 | Show the README diagram | "Alerts say something is wrong. Someone still has to find out why. This agent investigates, and a human decides." |
| 0:30 | `kubectl -n shop get pods` | "Three healthy services. The agent does not know what I will break." |
| 0:45 | `make demo-break FAULT=1 SERVICE=cart` | "I broke something. Nobody tells the agent what." |
| 0:50 | Wait about 80s for the alert | Use the talking points below |
| 2:10 | The proposal arrives about 15s after the alert | "Root cause, evidence, the formula, and what happens if I approve or reject." |
| 2:40 | Tap Custom value, type `128` | "I forgot the unit. It refuses instead of guessing." |
| 3:00 | Type `128Mi`, then confirm | "Same policy checks as the recommended value." |
| 3:10 | Wait about 70s | "Finished is not the same as healthy. Plain code checks that it stays healthy." |
| 4:20 | "Recovered" arrives, then `make postmortem LATEST=1` | "Written from the audit log by code, without an LLM." |
| 5:00 | Show the evaluation table | "6 of 9 on faults it had never seen. Let me show you the one it missed." |

The times come from two earlier runs and can differ.

## While you wait for the alert
1. The alert has a waiting time, so a short blip does not wake anyone.
2. The LLM only names a type of action. Plain code calculates the value.
3. The agent reads with a login that cannot change anything. Kubernetes enforces that.
4. An approval is tied to one exact action and expires after 10 minutes.

## The interviewer breaks it
Offer this menu, or let `make demo-break` choose at random.

| Number | Fault | Good result |
|---|---|---|
| 1 | Memory limit too low | Proposes a sized limit |
| 2 | Image tag does not exist | Proposes a rollback |
| 3 | Bad start command | Proposes a rollback, or escalates |
| 4 | Missing ConfigMap key | Escalates |
| 5 | Readiness probe on the wrong port | Proposes a fix |
| 6 | Service selector matches nothing | Escalates |
| 7 | CPU request too high | Proposes a lower request |
| 8 | Missing Secret | Escalates |

`make demo-break FAULT=<number> SERVICE=<payments, cart or auth>`

When it escalates, say: "Here a wrong automatic fix is worse than no fix, so it hands over with evidence."

**They want something else:** agree, but keep it inside the `shop` namespace. Say: "I have not tested this one, so we will both find out." Repair it with `make shop-up`, then `make demo-reset`. If it is still broken, run `make shop-down`, then `make demo`.

**Next round:** always run `make demo-reset` first. It can replace the pods, and memory sizing needs 10 minutes of history. Use fault 2 for the second round.

## The known gap: a wrong targetPort
Bring this up yourself. It shows that you know the limits.

```bash
kubectl -n shop patch svc cart --type=json \
  -p '[{"op":"replace","path":"/spec/ports/0/targetPort","value":9999}]'
kubectl -n shop get pods      # everything looks healthy
make triage SERVICE=cart SYMPTOM="requests fail"
make shop-up                  # repair
```

Say: "No alert fires, because every pod is Ready. The agent also missed this in all 3 evaluation runs, so expect it to be wrong. The next step is to probe services with real requests and make the agent check the Service."

## If something fails

| Problem | Do |
|---|---|
| The LLM is down or out of quota | `make demo REPLAY=1`, then `make demo-break`. Say that it is a recorded answer |
| Telegram is down | `make fix SERVICE=cart`, with approval in the terminal |
| No proposal after 3 minutes | `tail -f .state/receiver.log`, and explain what you see |
| The codespace is down | Show the evaluation results and the Actions page |
| The answer is wrong | Do not defend it. Show which safety check applies, then reject it |
