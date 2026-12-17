---
title: Werk
---

Werk builds agent workspaces and checks the work done in them. It supports Claude Code, Codex, Antigravity and Grok Build.

A workspace is a folder of numbered stages. Each stage has a contract that says what it reads and writes. A check closes each stage, and only `ws` writes its verdict.

## Install

Paste this prompt into Claude Code, Codex, Antigravity or Grok Build:

```text
Read https://getwerk.dev/start.md and install Werk for this harness.
```

Or run one line in your terminal:

```sh
curl -fsSL https://getwerk.dev/install.sh | sh
```

Or install directly in Claude Code:

```sh
claude plugin marketplace add werk-labs/werk
claude plugin install werk@werk
```

Werk works from the next session you start. For manual setup commands and starter prompts for all five kits, see [First five minutes](first-five-minutes.md). It needs Python 3.9 or newer on macOS or Linux.

## Start

- [First five minutes](first-five-minutes.md): install Werk, build a workspace and start a first run.

## Commands

- [ws version](commands/version.md): print the Werk version.
- [ws help](commands/help.md): list the commands.
- [ws guard](commands/guard.md): the hook that refuses a few kinds of writes.
- [ws journal](commands/journal.md): add a line to the journal.
- [ws brief](commands/brief.md): write NOW.md and print the status.
- [ws new](commands/new.md): build a workspace from a plan file, or adopt one.
- [ws make](commands/make.md): make a stage, run, check, decision or skill.
- [ws doctor](commands/doctor.md): report what stops or weakens a workspace.
- [ws check](commands/check.md): write the verdict of a stage for a run.

## Skills

Start a skill with `/werk:<name>` in Claude Code, `$werk:<name>` in Codex, `/<name>` in Antigravity, or `/werk:<name>` in Grok Build.

- [/werk:new](skills/new.md): build a workspace with you.
- [/werk:adopt](skills/adopt.md): take over an icm-architect workspace.
- [/werk:make](skills/make.md): add a stage, run, check, decision or skill.
- [/werk:status](skills/status.md): show where the work stands.
- [/werk:review](skills/review.md): record your verdict on an artifact.
- [/werk:doctor](skills/doctor.md): report what is wrong or weak.
- [/werk:learn](skills/learn.md): keep one lesson from a correction.
- [/werk:tools](skills/tools.md): check that the tools a kit needs are installed.

## Kits

A kit is a set of stages, checks and tools for one kind of work. You pick one when you run `/werk:new`.

- [The blank kit](kits/blank.md): stages that you choose, for any work that repeats.
- [The software kit](kits/software.md): a change to a code repository, from a spec to a pull request.
- [The design kit](kits/design.md): a screen and its look, from a brief to a review.
- [The video kit](kits/video.md): one video at a time from your own clips.
- [The photo kit](kits/photo.md): a shoot, from the originals to exported pictures.

## Rules

- [Nothing is deleted](rules/nothing-is-deleted.md): move a file to `_archive/` instead.
- [Only ws check writes a verdict](rules/only-ws-check-writes-a-verdict.md): an agent never writes a `check.md`.
- [The real source beats notes](rules/the-real-source-beats-notes.md): trust the source over a note.
- [Guard refusals](rules/guard-refusals.md): every refusal of the guard, with its way out.
- [Doctor findings](rules/doctor-findings.md): every finding of `ws doctor`, with its fix.

## Help

- [Troubleshooting](troubleshooting.md): a message you see, and the way out.
- [Changing a template or a check](changing-a-template-or-check.md): use your own file for one workspace.
- [Removing Werk](removing-werk.md): uninstall the plugin and clean the files it touched.
