---
description: Fix a misbehaving kit skill, instruction, prompt or template at its source repository so every project gets the change, not just this one.
argument-hint: What went wrong, e.g. "kit-python-service tells me to use a deprecated API"
agent: agent
---

# Improve the kit at its source

Turn a problem found in this project into a reviewed change to the shared kit.
Do not patch the installed copy and do not keep a local workaround.

## Input

- The user-supplied argument: what went wrong or what should change.
- The installed file or capability involved, if the user names one.

## Procedure

1. Load [kit-improve](../skills/kit-improve/SKILL.md) and follow its procedure.
2. Classify the change. If it is a fact about this project only, say so, add it
   to this project's own instructions instead, and stop.
3. Trace the installed file to its package and ask for the kit checkout path.
   Verify the checkout's origin and a clean tree before editing anything.
4. Reproduce the problem with a synthetic example that contains nothing from
   this project, and state the expected behavior.
5. Edit the owning source in the checkout and run `task check` plus the
   `task verify -- <gate>` checks covering the change there; CI runs the full gate.
6. Hand back the unstaged diff, the check results and the exact operator
   commands for the branch, commit, push and pull request. Git is read-only for
   agents; never run them yourself.

## Acceptance gates

- [ ] The change is in the owning source, not an installed or generated copy.
- [ ] The example is synthetic and no private material left this project.
- [ ] `task verify` output was read and reported exactly.
- [ ] Every Git mutation and remote action was left to the operator.

## Output

The change class, the owning source path, the verification result, and either
the pull request link or the exact operator commands.
