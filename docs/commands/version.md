---
title: ws version
---

`ws version` prints the version of Werk that is installed.

## Example

```sh
ws version
```

```text
1.1.0
```

## Usage

```text
ws version [-h]
```

`-h` or `--help` prints this usage and exits.

`ws` is the program Werk puts on the path inside a Claude Code session. Type `ws` alone to read its help.

## What it reads and writes

It reads the version from the plugin and writes nothing. It works in any folder, with or without a workspace.

## Exit codes

- `0`: the version was printed.
- `1`: a file error stopped the command. The message starts with `ws <name> could not finish`, and `<name>` is the command.
- `2`: `ws` could not read the command line, for example a flag it does not know.

## Messages

```text
ws could not read the command. Why: <what the parser said>. Next: ws help
```

Check what you typed against the usage line above. `ws help` lists every command.

```text
ws <name> could not finish. Why: <error>. Next: ws doctor
```

A file could not be read or written. The Why part names the error. Run `ws doctor` to see what is wrong.

## Limits

- It does not look for a newer version.
- `ws status` is not a command. `/werk:status` is the skill that prints the brief, and `ws brief` is the command behind it.
