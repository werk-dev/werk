<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/marks/werk-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="plugins/werk/assets/icon.svg">
  <img src="plugins/werk/assets/icon.svg" alt="Werk logo" width="64" height="64">
</picture>

# Werk

Werk gives your AI coding agent a structured workspace with clear stages, plain-English contracts, and automatic checks. It works in **Claude Code**, **Codex**, **Antigravity**, and **Grok Build**.

Version 1.1.0 ships five kits: **Software**, **Design**, **Video**, **Photo**, and **Blank**.

## Fastest way to start

### Option 1: Paste one prompt into your agent

Open Claude Code, Codex, Antigravity, or Grok Build and paste:

```text
Read https://getwerk.dev/start.md and install Werk for this harness.
```

Your agent checks your setup, installs the right plugin for its harness, verifies `ws`, and tells you how to start your first workspace.

### Option 2: Run one line in your terminal

macOS and Linux:

```sh
curl -fsSL https://getwerk.dev/install.sh | sh
```

Windows (PowerShell):

```powershell
git clone https://github.com/werk-labs/werk "$HOME\.werk"
pwsh "$HOME\.werk\scripts\install.ps1"
```

This clones Werk into `~/.werk` (`%USERPROFILE%\.werk` on Windows), installs `ws` (`ws.cmd` on Windows), and configures every supported harness found on your machine.

## Starter prompts for all five kits

After restarting your agent session, paste any of these prompts to try a kit:

- **Software (code repo or new app):** `Set up Werk here using the software kit. Ask for my test and lint commands, then guide me through my first feature from spec to pull request.`
- **Design (screens and landing pages):** `Set up Werk here using the design kit for a landing page. Create three visual drafts with mobile and desktop screenshots so I can pick one.`
- **Video (short videos from clips):** `Set up Werk here using the video kit. Link my footage folder read-only, survey the clips, and build a storyboard contact sheet before rendering.`
- **Photo (culling and exporting shoots):** `Set up Werk here using the photo kit. Link my originals folder read-only, generate a cull contact sheet, and guide me to final exports.`
- **Blank (any repeating workflow):** `Set up Werk here using the blank kit for a weekly team update. Propose three simple stages with a check at the end of each one.`

You can also invoke Werk skills directly: `/werk:new` in Claude Code or Grok Build, `$werk:new` in Codex, or `/new` in Antigravity.

## Manual install by harness

### Claude Code

```sh
claude plugin marketplace add werk-labs/werk
claude plugin install werk@werk
```

Invoke skills with `/werk:new`, `/werk:make`, `/werk:status`, `/werk:review`, `/werk:doctor`, `/werk:adopt`, `/werk:learn`, and `/werk:tools`.

### Codex

```sh
codex plugin marketplace add werk-labs/werk
codex plugin add werk@werk
```

Restart Codex, approve the Werk hooks once when prompted, and invoke skills with `$werk:new` (or pick them from `/skills`). Do not use `/werk:new` in Codex because `/` is reserved for built-in CLI commands.

### Antigravity

```sh
git clone https://github.com/werk-labs/werk.git ~/.werk
bash ~/.werk/scripts/install.sh --antigravity
```

Start a new session (`agy plugin list` shows `werk` with 8 skills, 1 agent, 1 rule, and 1 hook). Invoke skills with `/new`, `/make`, `/status`, or ask by name.

### Grok Build

```sh
git clone https://github.com/werk-labs/werk.git ~/.werk
bash ~/.werk/scripts/install.sh --grok
```

Invoke skills with `/werk:new`, `/werk:make`, or `/new`.

### Requirements

Needs Python 3.9 or newer on macOS, Linux, or Windows.

## Start

Read [the first five minutes](docs/first-five-minutes.md) or visit [getwerk.dev](https://getwerk.dev).

## Docs

[The docs](docs/index.md) have a page for every command, skill, kit and rule. When something fails, read [Troubleshooting](docs/troubleshooting.md). The [plugin README](plugins/werk/README.md) is the short summary that ships with the plugin.

## Remove

See [Removing Werk](docs/removing-werk.md).

## Built by

Built by **João Paulo Santos** ([@jonaspauleta](https://github.com/jonaspauleta)) · [X](https://x.com/jonaspauleta) · [LinkedIn](https://www.linkedin.com/in/joao-p-c-santos/).

## Credits

See [CREDITS.md](CREDITS.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Security

See [SECURITY.md](SECURITY.md).
