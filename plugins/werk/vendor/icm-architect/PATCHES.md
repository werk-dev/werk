# Patches to vendored files

links.py is unchanged. index.py carries one patch.

## index.py, line 71

- What: `(folder / "_index.md").write_text(..., newline="\n")` became `open(folder / "_index.md", "w", encoding="utf-8", newline="\n")` followed by `out.write(...)`.
- Why: `Path.write_text` takes no `newline` argument before Python 3.10. Werk's floor is Python 3.9, where the original call raises TypeError. The patch writes the same bytes, with "\n" line endings.
