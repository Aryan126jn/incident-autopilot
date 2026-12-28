# 0043. Blameless format without identities

## Context

The audit log stores who approved a change. The Google SRE practice is to look for causes in systems and process, because people hide problems when they expect blame.

## Decision

Follow the sections of the Google SRE postmortem template. Refer to roles such as "the approver", never to names or ids. Owners of action items are left for a person to assign.

## Alternatives considered

- Show the approver: useful for an audit, but the audit log already has it.
- Guess an owner: it would be an invented fact.

## Consequences

Reports can be shared. Whoever needs the identity must read the audit log.
