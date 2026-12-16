# {{name}}

{{purpose}}

## Where things live

| Folder | What it holds |
|---|---|
| `stages/` | the steps of the work, in order; each one's `CONTEXT.md` is its contract |
| `_shared/` | what every run reads: preferences, setup answers, decisions |
| `_templates/` | starting copies for new work; made the first time one is needed |
| `_tools/` | scripts: `links.py` finds broken links and inputs, `index.py` builds indexes |
| `_meta/` | `workspace.json` and the session journal |
| `_archive/` | old files, moved here instead of deleted; made when first used |

## Route by what just happened

| If | Go to | Then stop at |
|---|---|---|
| starting a new {{run_word}} | [{{first_stage}}](stages/{{first_stage}}/CONTEXT.md) | the stage's check |
| a stage passed its check | the next numbered stage | that stage's check |
| asked for status | scan `stages/*/output/*/check.md` | report what exists |

## Where to look

1. The process map: [CONTEXT.md](CONTEXT.md).
2. The contract and folder of the stage you are in.
3. The real source{{sources}}
4. Preferences in [_shared/preferences.md](_shared/preferences.md), then decisions in `_shared/decisions/`.
{{kit_refs}}
When a note disagrees with the real source, trust the source and flag the note as stale.

## Hard rules

1. Nothing is deleted: move it to `_archive/` instead.
2. Only `ws check` writes a verdict; never write a `check.md` yourself.
3. The real source beats notes.
{{kit_rules}}
How this workspace differs from plain icm-architect: [_shared/werk.md](_shared/werk.md).

When naming a Werk skill to the person, use their harness prefix: `$werk:<name>` in Codex, `/<name>` in Antigravity, and `/werk:<name>` in Claude Code or Grok Build.

Without the Werk plugin: follow these rules by hand and skip the /werk: commands.
