import os
import sys
import subprocess
import unittest

from helpers import PLUGIN, TmpCase, make_tmp

VENDOR = os.path.join(PLUGIN, "vendor", "icm-architect")

NOTE = "---\ntitle: %s\ndescription: A note\n---\n# %s\n"


def run_script(name, args, cwd):
    return subprocess.run(
        [sys.executable, "-I", os.path.join(VENDOR, name)] + args,
        cwd=cwd,
        capture_output=True,
        text=True,
    )


class VendorTest(TmpCase):
    def make_notes(self):
        tmp = make_tmp()
        notes = os.path.join(tmp, "notes")
        os.mkdir(notes)
        for name in ("one", "two"):
            with open(os.path.join(notes, name + ".md"), "w") as f:
                f.write(NOTE % (name, name))
        return tmp

    def test_index_writes_index_with_newline_endings(self):
        tmp = self.make_notes()
        result = run_script("index.py", ["notes"], tmp)
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(os.path.join(tmp, "notes", "_index.md"), "rb") as f:
            data = f.read()
        self.assertIn(b"[one](one.md)", data)
        self.assertIn(b"[two](two.md)", data)
        self.assertNotIn(b"\r", data)

    def test_links_runs_clean_on_small_folder(self):
        tmp = self.make_notes()
        result = run_script("links.py", [tmp], tmp)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
