# 0050. Evaluate triage directly, plus one full run

## Context

A run through the alert, Telegram and approval takes minutes and needs a person each time.

## Decision

Scored runs call `investigate()` directly with a service and a generic symptom. They then calculate the proposal, but never apply it. One separate run goes through the complete pipeline with a real alert and a real approval.

Scored runs use one provider, without the fallback, so that a result belongs to one model.

## Alternatives considered

- **Every run through the pipeline:** more realistic, but slow and it needs a person for each approval.
- **Keep the fallback on:** closer to production, but mixes two models in one result.

## Consequences

- Many runs are possible without a person.
- Detection by alerts is not part of the score. It is checked separately.
- Provider errors are more visible than in production, where the fallback takes over.
