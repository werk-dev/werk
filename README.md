# Werk

Werk builds agent workspaces and checks the work done in them. It supports Claude Code, Codex, Antigravity and Grok Build.

A workspace is a folder of numbered stages. Each stage has a contract and a check. Kits give you a starting point for a kind of work. Version 0.5.0 ships the blank, software, design, video and photo kits.

## Install

### Claude Code

```sh
claude plugin marketplace add werk-dev/werk
claude plugin install werk@werk
```

Inside a Claude Code session the plugin puts `ws` on the path. It needs Python 3.9 or newer on macOS or Linux. Windows is not supported.

### Codex, Antigravity and Grok Build

Clone this repository and run the installer for your harness (or all three). It links `ws` into `~/.local/bin/ws` and wires the native manifests, skills, hooks and reviewer agent without overwriting existing files:

```sh
bash scripts/install.sh --all
```

Use `--codex`, `--antigravity` or `--grok` for one harness, `--dry-run` to preview, and `--uninstall` to remove the symlinks.

## Start

Start with [the first five minutes](docs/first-five-minutes.md). It takes you from an install to a first run.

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
