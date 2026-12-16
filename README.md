# Werk

Werk builds agent workspaces and checks the work done in them. It supports Claude Code, Codex, Antigravity and Grok Build.

A workspace is a folder of numbered stages. Each stage has a contract and a check. Kits give you a starting point for a kind of work. Version 0.5.0 ships the blank, software, design, video and photo kits.

## Install

### Claude Code

```sh
claude plugin marketplace add werk-dev/werk
claude plugin install werk@werk
```

Invoke skills with `/werk:new`, `/werk:make`, `/werk:status`, `/werk:review`, `/werk:doctor`, `/werk:adopt`, `/werk:learn`, and `/werk:tools`. Inside a Claude Code session the plugin puts `ws` on the path automatically.

### Codex

```sh
codex plugin marketplace add werk-dev/werk
codex plugin add werk@werk
```

Restart Codex, then invoke skills with `$werk:new` (or pick them from `/skills`). Do not use `/werk:new` in Codex, because `/` is reserved for built-in CLI commands. To put `ws` on your shell `PATH`, link `plugins/werk/bin/ws` into `~/.local/bin/ws` (or run `bash scripts/install.sh --codex` from a clone).

### Antigravity

Clone this repository and link the native plugin plus `ws`:

```sh
git clone https://github.com/werk-dev/werk.git ~/.werk
bash ~/.werk/scripts/install.sh --antigravity
```

Start a new Antigravity session (`agy plugin list` should show `werk` with 8 skills, 1 agent, 1 rule, and 1 hook). Invoke skills with `/new`, `/make`, `/status`, `/review`, `/doctor`, `/adopt`, `/learn`, or `/tools`, or ask by name (for example, "set up a Werk workspace here").

### Grok Build

Clone this repository and link the plugin plus `ws`:

```sh
git clone https://github.com/werk-dev/werk.git ~/.werk
bash ~/.werk/scripts/install.sh --grok
```

Invoke skills with `/werk:new`, `/werk:make`, or `/new`. Pass `--all` to `scripts/install.sh` to wire Antigravity, Grok Build, and `~/.local/bin/ws` together.

### Requirements

Needs Python 3.9 or newer on macOS or Linux. Windows is not supported natively (use WSL).

## Start

Start with [the first five minutes](docs/first-five-minutes.md). It takes you from an install to a first run across all four harnesses.

## Docs

[The docs](docs/index.md) have a page for every command, skill, kit and rule. When something fails, read [Troubleshooting](docs/troubleshooting.md). The [plugin README](plugins/werk/README.md) is the short summary that ships with the plugin.

## Remove

See [Removing Werk](docs/removing-werk.md).

## Credits

See [CREDITS.md](CREDITS.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Security

See [SECURITY.md](SECURITY.md).
