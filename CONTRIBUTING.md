# Contributing to Werk

Werk is small on purpose. This page says how to change it.

## Run the tests

Run both commands from the top of the repository. Each must end in `OK`.

```
python3 -W error -m unittest discover -s tests
/usr/bin/python3 -W error -m unittest discover -s tests
```

The first uses the `python3` on your path. The second must be Python 3.9, the oldest version Werk supports. Run `/usr/bin/python3 --version` first. If it prints another version, run the second command with any Python 3.9 you have, such as `python3.9`. Add `-p 'test_docs.py'` to run one file. The plugin must also pass `claude plugin validate ./plugins/werk --strict`.

## Change the code

- Write for Python 3.9 and use the standard library only.
- Send one pull request for each change.
- Write a failing test first. Watch it fail for the right reason. Then change the code.

## Change the docs

The docs are Markdown files in `docs/`. A test checks every page that lists a command, flag, stage, rule or message. It reads the same list from the code.

When the code changes, change its page in the same pull request. The docs tests fail until you do. Write for a person who knows Claude Code and nothing of Werk. Use plain words and sentences of 20 words or fewer.

## The site

The documentation site is built from `docs/` in CI only. You need not build it. CI builds it, checks every link in the built pages and keeps the pages as an artifact.
