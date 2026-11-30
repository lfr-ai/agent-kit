---
description: Reflect on the finished task and record only durable, evidenced lessons in their single owning place, preferring a check over prose.
argument-hint: Optional topic, e.g. a failure or surprise worth capturing
agent: agent
---

# Reflect and record durable lessons

Turn what this session learned into one improvement that prevents a repeat,
without filling memory with transcripts or one-off details.

## Input

- The current conversation and the changes it produced.
- The user-supplied argument may name a specific failure, surprise, or
  decision to focus on.

## Procedure

1. Load [kit-context-onboarding](../skills/kit-context-onboarding/SKILL.md) and
   follow its [self-reflection loop](../skills/kit-context-onboarding/references/self-reflection.md);
   it owns candidate collection, destinations, the quality bar and anti-patterns.
2. Focus candidates on the user-supplied argument when one is given; discard
   anything task-specific, unverified or already documented.
3. Before writing, read the target file and search it for an existing entry;
   update or supersede instead of duplicating.
4. If the right fix is a code or policy change outside the current task,
   propose it instead of making it.

## Acceptance gates

- [ ] Each recorded lesson has evidence and a concrete future action.
- [ ] No lesson exists in two places.
- [ ] Nothing sensitive or transient was written.
- [ ] Zero lessons is an acceptable, reported outcome.

## Output

A short table (lesson, evidence, destination, action taken or proposed),
followed by the paths changed. If nothing qualified, say so in one line.
