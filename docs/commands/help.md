---
title: ws help
---

`ws help` lists every `ws` command with one line on what it does.

## Example

```sh
ws help
```

```text
usage: ws [-h] {version,help,guard,journal,brief,new,make,doctor,check} ...

Build and run agent workspaces.

positional arguments:
  {version,help,guard,journal,brief,new,make,doctor,check}
    version             print the Werk version
    help                show this help
    guard               PreToolUse hook: refuse a few kinds of writes
    journal             append a line to the journal
    brief               write NOW.md and print the status
    new                 build a workspace from a plan file, or adopt one
    make                make a stage, run, check, decision or skill
    doctor              report what stops or weakens this workspace
    check               write the verdict of a stage for a run

options:
  -h, --help            show this help message and exit
```

## Usage

```text
ws help [-h]
```

`-h` or `--help` prints this usage and exits.

Type `ws` with no command to get the same text. Each command also takes `-h` or `--help` and prints its own usage line.

## What it reads and writes

It reads nothing and writes nothing. It works in any folder, with or without a workspace.

## Exit codes

- `0`: the help was printed.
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

- The help lists the commands, not their flags. The page of each command lists its flags.
- Python 3.9 heads the last block `optional arguments:` where newer Python says `options:`.
- `ws status` is not a command. `/werk:status` is the skill that prints the brief, and `ws brief` is the command behind it.
