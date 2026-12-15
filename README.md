# Werk

Werk is a Claude Code plugin. It builds and checks agent workspaces.

A workspace is a folder of numbered stages. Each stage has a contract and a check. Kits give you a starting point for a kind of work. Version 0.4.0 ships the blank, software, design, video and photo kits. The software kit needs git; `gh` is optional. `ws` itself never opens a network connection, but the kit's `05_ship` check script runs `gh`. A check script exits 0 (pass), 1 (fail), 3 (partial pass) or 4 (a person decides). See [the plugin README](plugins/werk/README.md).

## Install

```
claude plugin marketplace add werk-dev/werk
claude plugin install werk@werk
```

Inside a Claude Code session the plugin puts `ws` on the path. It needs Python 3.9 or newer on macOS or Linux; Windows is not supported in 0.4.0.

## Remove

Uninstall the plugin in Claude Code, then delete the block between `<!-- werk:start -->` and `<!-- werk:end -->` in your instruction file and the `# werk:start` block in .gitignore. The workspace folders are plain files and stay.

## Credits

See [CREDITS.md](CREDITS.md).
