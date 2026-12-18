# Questions, session modes and real user decisions

## Procedure

1. Identify the host, harness, session mode and whether the caller is the main
   agent or a worker. Tool availability does not prove that a person can answer.
2. Read existing requirements before asking. Resolve routine implementation
   details from evidence; ask only when the answer changes the outcome.
   Delegation, parallel execution and the number of workers are routine
   orchestration choices: decide them and never ask about them.
3. Workers return unresolved questions, options and their consequences to the
   coordinator. Only the main conversation asks the requester; do not assume a
   subagent's read-only chat has an interactive input surface.
4. When the main conversation is known to be interactive, use the native
   question tool if the host and selected agent expose it. Batch related
   decisions and wait for a real answer. If the tool is absent, the mode is
   unknown, or the host auto-answers, stop using the question tool for that
   decision. In the main handoff, mark it **Awaiting requester decision** and
   record the choice needed, the options and consequences, and what cannot
   proceed. Resume dependent work only after an explicit requester answer.
5. In unattended or Autopilot mode, do not invoke a question tool expecting a
   human response. Continue independent work and disclose only safe, reversible
   assumptions. An experiment may use a clearly labelled provisional value,
   never a new acceptance criterion or claimed user choice.
6. Treat empty, skipped, cancelled, timed-out, unavailable and automatic replies
   as unanswered, not consent. Respect explicit cancellation; do not repeatedly
   ask through another tool. Defer consequential product semantics, risk
   tolerance, acceptance thresholds, destructive actions and authorization.
   Return the unresolved decision, its impact and the exact input needed.
7. Preserve permission boundaries. Tool auto-approval is not product-decision
   approval, and neither a prompt nor this procedure overrides host policy.

## VS Code recovery

The Copilot harness separates **mode** (`interactive`, `plan`, `autopilot`) from
**approvals** (`manual`, `assisted`, `allowAll`). Autopilot keeps working without
waiting for user input. Allow all only changes ordinary tool confirmations;
it is not necessary to use Autopilot to avoid routine approval prompts.

If questions immediately show "The user is not available", check the active
session mode first. Select **Agent** (interactive) or **Plan**, rather than
**Autopilot**, in the mode picker. Leave approval permissions unchanged unless
the operator intentionally changes them. A resumed session can retain its mode;
changing a new-session default does not switch an existing conversation.

For a supported VS Code Copilot workspace, merge these keys into the existing
settings, preserving the approval policy:

```json
{
  "chat.defaultConfiguration": {"mode": "interactive"},
  "chat.autoReply": false
}
```

`chat.autoReply` is experimental and host/version-specific; inspect the installed
settings schema before relying on it. Setting it to false does not override an
explicitly selected Autopilot session. `chat.permissions.default` configures the
deprecated Local harness, not the Copilot harness. In a multi-root window,
window-scoped keys belong in the `.code-workspace` settings, not a folder file.
APM delivers guidance; it does not merge editor templates into consumer settings
or reconfigure running sessions. CLI and Claude hosts require their own native
interactive setup; VS Code keys do not configure them.

If interactive questions still do not appear, record the exact host/version,
effective settings, caller and sanitized question result. Reproduce in the main
conversation with one harmless choice before investigating UI/transport logs.
Do not reset permissions, enable global auto-approval, patch the host, or declare
that a person declined a question they never received.

## Verification

Use the [certification worksheet](../assets/certification.md.template). In a
disposable interactive main session, ask one harmless choice with no default
and confirm it stays pending until the person selects an answer. Repeat with
an explicit cancellation and confirm dependent work stops. Test both the stock
agent and the selected custom coordinator; if the coordinator has no native
question tool, verify that it reports the blocker instead. Have a worker return
one unresolved decision and confirm the coordinator handles it.
In a separate unattended session, confirm safe assumptions are labelled and
consequential choices remain unresolved. Record actual observations; source,
settings and APM smoke checks cannot certify this UI behavior.

## Sources

- [VS Code approvals and Autopilot](https://code.visualstudio.com/docs/agents/run/approvals)
- [VS Code AI settings](https://code.visualstudio.com/docs/agents/reference/ai-settings)
- [VS Code subagent surfaces and harness differences](https://code.visualstudio.com/docs/agents/run/subagents)
- [VS Code settings precedence](https://code.visualstudio.com/docs/configure/settings)
