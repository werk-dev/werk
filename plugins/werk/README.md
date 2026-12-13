# Werk plugin

Werk builds and runs agent workspaces: stages with contracts, checks with verdicts, and a guard, for any kind of work. Version 0.1.0 ships the blank kit.

Werk needs Claude Code. claude.ai refuses plugins that have a `bin/` folder.

## Install

```
claude plugin marketplace add werk-dev/werk
claude plugin install werk@werk
```

## Using ws

Inside a Claude Code session the plugin puts `ws` on the path; the launcher re-starts itself with `python3 -I`, so the program's own imports are isolated (Python's start-up files can still run before that re-start). It needs Python 3.9 or newer on macOS or Linux; Windows is not supported in 0.1.0.

## Removing Werk

Uninstall the plugin in Claude Code, then delete the block between `<!-- werk:start -->` and `<!-- werk:end -->` in your instruction file and the `# werk:start` block in .gitignore. The workspace folders are plain files and stay.

## Known limits of the guard

`ws check` runs the check scripts a workspace holds, so run it only in a workspace you trust.


The guard reads Write, Edit and plain shell commands: redirects, and the commands tee, touch, rm, cp and mv, also after cd or pushd. It is a best-effort reader. It cannot see:

- paths held in variables or built by expansion
- options that take a value (`cp -t dir`, `touch -r ref`)
- `sudo`, `env`, `xargs`, `find -delete` and other wrappers
- other programs that write (`sed -i`, `dd`, `ln`, `install`, `truncate`, `python3 -c`, script files, a tool's own output argument)
- `[[ a > b ]]` and `(( a > b ))`
- the `<>` redirect
- `case` patterns
- ANSI-C quotes `$'..'`
- process substitution
- aliases, functions, `eval`
- a session whose working folder is outside the workspace
- moving a file out of a passed run (the guard reads only the destination of mv)
