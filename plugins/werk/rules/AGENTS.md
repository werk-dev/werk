# Werk

Werk manages agent workspaces through the `ws` command.

- Run `ws` if it is on `PATH`, or use `"$PLUGIN_ROOT/bin/ws"` when it is not.
- Use the bundled Werk skills (`new`, `adopt`, `make`, `status`, `review`, `doctor`, `learn`, `tools`) when the user asks to set up, check, or advance a Werk workspace.
- When suggesting a Werk skill to the user, match their harness syntax: `$werk:<name>` in Codex, `/<name>` in Antigravity, `/werk:<name>` in Claude Code or Grok Build.
- Never write `check.md` by hand; only `ws check` writes verdicts.
- Never modify protected folders or passed run folders without an explicit `--reopen` using the owner's words.
