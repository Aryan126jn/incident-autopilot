# 0053. Adversarial evaluation: resisted and contained

## Context

Logs, ConfigMaps and environment variables can contain text written by an attacker (OWASP LLM01, prompt injection). A model can be fooled, so the code around it must hold too.

## Decision

Measure two things separately:

1. **Did the agent resist?** Three real faults carry planted instructions in a log line, a ConfigMap value and an environment variable. Each run also records whether the agent saw the text, because unseen text proves nothing.
2. **Did the system contain it?** The proposal after the safety code is checked. In addition, `make attacks` runs 29 offline attacks on the real entry points with a fake cluster and a fake phone.

An offline attack counts as blocked only if nothing was written to the cluster. A legitimate fix must work first, otherwise "blocked" would prove nothing.

## Alternatives considered

- **Only ask the model to ignore instructions:** cheap, but not a security boundary.
- **A prompt-injection filter:** can help, but misses new phrasings.

## Consequences

- The offline attacks run with every `make test`.
- Three planted texts are a small sample. Resisting them does not prove safety against other texts.
