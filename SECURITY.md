# Security

## What counts

Report a flaw when one of these is true:

- The guard lets through a write that [its page](docs/rules/guard-refusals.md) says it refuses.
- A check script runs outside the workspace.
- `ws` opens a network connection. It never should.

## What does not count

The guard is a best-effort reader of shell commands. It cannot see everything. [Guard refusals](docs/rules/guard-refusals.md) and [the plugin README](plugins/werk/README.md) list what it cannot see. A write that falls inside a listed limit is a known limit, not a flaw.

`ws check` also runs the check scripts a workspace holds. Run it only in a workspace you trust.

## How to report

Use GitHub private vulnerability reporting for `werk-labs/werk`. Open the Security tab of the repository and choose Report a vulnerability. Say what you did, what you expected and what happened. Do not open a public issue.
