import os
import subprocess

from helpers import TmpCase, run_ws
from test_scaffold import make_repo, tree, write_plan

BLOCK = (b"<!-- werk:start -->\n"
         b"## Werk\n"
         b"Specs, plans and decisions for this repository live in werk/. "
         b"Read werk/AGENTS.md before planning a change.\n"
         b"@werk/AGENTS.md\n"
         b"<!-- werk:end -->\n")
PARENT_BLOCK = BLOCK.replace(b"@werk/AGENTS.md", b"@../werk/AGENTS.md")


def read(repo, rel):
    with open(os.path.join(repo, rel), "rb") as handle:
        return handle.read()


def new_in(repo):
    return run_ws(["new", write_plan(), "--dir", repo], cwd=repo)


class InstructionFileTest(TmpCase):
    def new(self, files):
        repo = make_repo(files)
        result = new_in(repo)
        self.assertEqual(result.returncode, 0, result.stderr)
        return repo

    def assert_appended(self, repo, rel, original):
        data = read(repo, rel)
        self.assertEqual(data[:len(original)], original)
        self.assertTrue(data.endswith(BLOCK))
        self.assertEqual(data, original + b"\n" + BLOCK)

    def test_neither(self):
        repo = self.new({})
        self.assertEqual(read(repo, "AGENTS.md"), BLOCK)
        self.assertEqual(read(repo, "CLAUDE.md"), b"@AGENTS.md\n")

    def test_only_claude_md(self):
        repo = self.new({"CLAUDE.md": b"# Team\n"})
        self.assert_appended(repo, "CLAUDE.md", b"# Team\n")
        self.assertFalse(os.path.exists(os.path.join(repo, "AGENTS.md")))

    def test_only_dot_claude_claude_md_uses_parent_import(self):
        repo = self.new({".claude/CLAUDE.md": b"# Team\n"})
        self.assertEqual(read(repo, ".claude/CLAUDE.md"), b"# Team\n\n" + PARENT_BLOCK)
        self.assertFalse(os.path.exists(os.path.join(repo, "CLAUDE.md")))
        self.assertFalse(os.path.exists(os.path.join(repo, "AGENTS.md")))

    def test_only_agents_md_also_creates_claude_md(self):
        repo = self.new({"AGENTS.md": b"# Agents\n"})
        self.assert_appended(repo, "AGENTS.md", b"# Agents\n")
        self.assertEqual(read(repo, "CLAUDE.md"), b"@AGENTS.md\n")

    def test_both_with_import(self):
        for line in (b"@AGENTS.md", b"@./AGENTS.md"):
            claude = b"# Team\n" + line + b"\n"
            repo = self.new({"CLAUDE.md": claude, "AGENTS.md": b"# Agents\n"})
            self.assert_appended(repo, "AGENTS.md", b"# Agents\n")
            self.assertEqual(read(repo, "CLAUDE.md"), claude)

    def test_both_without_import(self):
        claude = b"# Team\nSee @AGENTS.md for more.\n"
        repo = self.new({"CLAUDE.md": claude, "AGENTS.md": b"# Agents\n"})
        self.assert_appended(repo, "CLAUDE.md", claude)
        self.assertEqual(read(repo, "AGENTS.md"), b"# Agents\n")

    def test_no_final_newline(self):
        repo = self.new({"CLAUDE.md": b"# Team"})
        self.assertEqual(read(repo, "CLAUDE.md"), b"# Team\n\n" + BLOCK)

    def test_crlf_file_keeps_crlf_and_earlier_bytes(self):
        original = b"# Team\r\nRule one\r\n"
        repo = self.new({"CLAUDE.md": original})
        self.assertEqual(read(repo, "CLAUDE.md"), original + b"\r\n" + BLOCK.replace(b"\n", b"\r\n"))

    def test_existing_block_is_refused(self):
        repo = make_repo({"CLAUDE.md": b"# Team\n\n" + BLOCK})
        before = tree(repo)
        result = new_in(repo)
        self.assertEqual(result.returncode, 2)
        self.assertIn("werk:start", result.stderr)
        self.assertEqual(tree(repo), before)

    def test_claude_local_md_untouched(self):
        local = b"# Mine\nprivate\n"
        repo = self.new({"CLAUDE.md": b"# Team\n", "CLAUDE.local.md": local})
        self.assertEqual(read(repo, "CLAUDE.local.md"), local)
        status = subprocess.run(["git", "status", "--porcelain", "CLAUDE.local.md"], cwd=repo,
                                capture_output=True, text=True)
        self.assertEqual(status.stdout, "")


if __name__ == "__main__":
    import unittest

    unittest.main()
