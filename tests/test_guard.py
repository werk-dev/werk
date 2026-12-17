import contextlib
import io
import json
import os
import shutil
from shlex import quote as shlex_quote
import unittest
from unittest import mock

from helpers import LAYOUTS, TmpCase, make_dir_link, make_kits, make_workspace, run_ws

PROTECTED = "WERK-GUARD: footage/ is protected"
ARCHIVE = "WERK-GUARD: _archive files are not edited"
PASSED = "WERK-GUARD: this run has passed"
CHECK = "WERK-GUARD: only ws check writes check.md"
NO_RUN = "WERK-GUARD: no run named "
ORIGINALS = "WERK-GUARD: originals/ is protected"


class GuardTest(TmpCase):
    layout = "root"

    def setUp(self):
        self.ws, self.root, self.sub = make_workspace(
            self.layout, stages=("01_brief", "02_script"), protected=["footage/"])
        for d in ("footage", "_archive", "stages/01_brief/output/teaser",
                  "stages/01_brief/output/done", "stages/02_script/output/done"):
            os.makedirs(os.path.join(self.ws, d))
        with open(os.path.join(self.ws, "_archive", "old.md"), "w") as f:
            f.write("old\n")
        with open(os.path.join(self.ws, "stages/01_brief/output/done/check.md"), "w") as f:
            f.write("pass\nscript, 2026-12-13\n")
        self.outside = os.path.join(os.path.dirname(self.root), "outside workspace")
        os.makedirs(self.outside)

    def guard(self, tool, tool_input, cwd=None):
        cwd = cwd or self.ws
        payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input,
                   "cwd": cwd, "session_id": "t"}
        r = run_ws(["guard"], cwd=cwd, stdin=json.dumps(payload))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr, "")
        return r.stdout.strip()

    def reason(self, out, start):
        self.assertTrue(out, "expected a deny, got nothing")
        o = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(o["hookEventName"], "PreToolUse")
        self.assertEqual(o["permissionDecision"], "deny")
        text = o["permissionDecisionReason"]
        self.assertTrue(text.startswith(start), text)
        self.assertIn(". Why: ", text)
        self.assertIn("Next: ", text)
        return text

    def p(self, rel):
        return os.path.join(self.ws, rel)

    def test_denies_write_into_protected(self):
        out = self.guard("Write", {"file_path": self.p("footage/x.txt"), "content": "hi"})
        self.assertEqual(self.reason(out, PROTECTED), PROTECTED + ". Why: it is on the protected list of this "
                         "workspace. Next: write somewhere else, or ask the owner to change _meta/workspace.json")

    def test_denies_bash_redirect_into_protected(self):
        self.reason(self.guard("Bash", {"command": "echo hi > footage/x.txt"}), PROTECTED)

    def test_allows_new_file_in_archive(self):
        self.assertEqual(self.guard("Write", {"file_path": self.p("_archive/new.md"), "content": "x"}), "")

    def test_allows_mv_into_archive(self):
        self.assertEqual(self.guard("Bash", {"command": "mv notes.md _archive/"}), "")

    def test_denies_edit_of_existing_archive_file(self):
        out = self.guard("Edit", {"file_path": self.p("_archive/old.md"), "old_string": "old", "new_string": "new"})
        self.assertEqual(self.reason(out, ARCHIVE), ARCHIVE + ". Why: the archive is a record. "
                         "Next: copy the file out of _archive and edit the copy")

    def test_denies_write_into_passed_run(self):
        out = self.guard("Write", {"file_path": self.p("stages/01_brief/output/done/brief.md"), "content": "x"})
        self.assertEqual(self.reason(out, PASSED), PASSED + ". Why: a passed stage is locked. "
                         "Next: ws check 01_brief done --reopen \"<the owner's words>\"")

    def test_allows_write_into_open_run(self):
        self.assertEqual(self.guard("Write", {"file_path": self.p("stages/01_brief/output/teaser/brief.md"), "content": "x"}), "")

    def test_allows_write_into_later_stage_of_known_run(self):
        self.assertEqual(self.guard("Write", {"file_path": self.p("stages/02_script/output/teaser/script.md"), "content": "x"}), "")

    def test_denies_write_of_check_md(self):
        out = self.guard("Write", {"file_path": self.p("stages/01_brief/output/teaser/check.md"), "content": "pass\n"})
        self.assertEqual(self.reason(out, CHECK), CHECK + ". Why: a verdict comes from a check. "
                         "Next: ws check 01_brief teaser")

    def test_denies_write_into_unknown_run(self):
        out = self.guard("Write", {"file_path": self.p("stages/02_script/output/teasr/x.md"), "content": "x"})
        self.assertEqual(self.reason(out, NO_RUN), NO_RUN + "teasr. Why: a run starts in the first stage. "
                         "Next: ws make run teasr")

    def test_denies_bash_redirect_quoted_absolute_path_with_space(self):
        self.reason(self.guard("Bash", {"command": "printf 'hi' > \"%s\"" % self.p("footage/x.txt")}), PROTECTED)

    def test_denies_bash_cd_then_redirect(self):
        self.reason(self.guard("Bash", {"command": "cd footage && echo hi > x.txt"}), PROTECTED)

    def test_denies_bash_mkdir_then_redirect_after_cd_to_workspace(self):
        cmd = "cd \"%s\" && mkdir -p footage && printf 'hi' > footage/x.txt && cat footage/x.txt" % self.ws
        self.reason(self.guard("Bash", {"command": cmd}, cwd=self.sub), PROTECTED)

    def test_allows_bash_read_of_protected(self):
        self.assertEqual(self.guard("Bash", {"command": "ls -la footage 2>/dev/null; cat footage/x.txt"}), "")

    def test_allows_bash_with_unbalanced_quote(self):
        self.assertEqual(self.guard("Bash", {"command": "echo \"it's fine"}), "")

    def test_silent_outside_workspace(self):
        out = self.guard("Write", {"file_path": os.path.join(self.outside, "footage/x.txt"), "content": "x"},
                         cwd=self.outside)
        self.assertEqual(out, "")

    def test_denies_first_stage_run_made_by_hand(self):
        out = self.guard("Write", {"file_path": self.p("stages/01_brief/output/fresh/x.md"), "content": "x"})
        self.reason(out, NO_RUN + "fresh")

    def test_allows_file_directly_in_output(self):
        self.assertEqual(self.guard("Write", {"file_path": self.p("stages/01_brief/output/notes.md"), "content": "x"}), "")

    def test_symlink_and_dotdot_cannot_dodge(self):
        make_dir_link(self.p("footage"), self.p("link"))
        self.reason(self.guard("Write", {"file_path": self.p("link/x.txt"), "content": "x"}), PROTECTED)
        self.reason(self.guard("Write", {"file_path": self.p("_archive/../footage/x.txt"), "content": "x"}), PROTECTED)

    def test_relative_path_from_sub_folder(self):
        rel = os.path.relpath(self.p("footage/x.txt"), self.sub)
        self.reason(self.guard("Write", {"file_path": rel, "content": "x"}, cwd=self.sub), PROTECTED)

    def test_runs_off_allows_write_into_output_but_not_of_check_md(self):
        ws, _, _ = make_workspace(self.layout, stages=("01_x",), run_folders=False)
        os.makedirs(os.path.join(ws, "stages", "01_x", "output"))
        draft = os.path.join(ws, "stages", "01_x", "output", "draft.md")
        self.assertEqual(self.guard("Write", {"file_path": draft, "content": "x"}, cwd=ws), "")
        check = os.path.join(ws, "stages", "01_x", "output", "check.md")
        self.reason(self.guard("Write", {"file_path": check, "content": "pass\n"}, cwd=ws), CHECK)

    def test_broken_config_allows_everything(self):
        with open(self.p("_meta/workspace.json"), "w") as f:
            f.write("[")
        self.assertEqual(self.guard("Write", {"file_path": self.p("footage/x.txt"), "content": "x"}), "")

    def test_heredoc_and_variable_pass_without_crash(self):
        self.assertEqual(self.guard("Bash", {"command": 'cat <<EOF > "$D/x"\nhi\nEOF'}), "")

    def test_denies_check_md_directly_in_stages(self):
        self.reason(self.guard("Write", {"file_path": self.p("stages/check.md"), "content": "x"}), CHECK)

    def test_denies_rm_of_passed_run_folder(self):
        self.reason(self.guard("Bash", {"command": "rm -rf stages/01_brief/output/done"}), PASSED)

    def test_denies_rm_of_stage_folder_holding_a_passed_run(self):
        out = self.guard("Bash", {"command": "rm -rf stages/01_brief"})
        self.assertIn("ws check 01_brief done", self.reason(out, PASSED))
        self.reason(self.guard("Bash", {"command": "rm -r stages/01_brief/output"}), PASSED)

    def test_allows_rm_of_loose_file_in_output(self):
        open(self.p("stages/01_brief/output/loose.md"), "w").close()
        self.assertEqual(self.guard("Bash", {"command": "rm stages/01_brief/output/loose.md"}), "")

    def test_allows_rm_of_run_folder_not_passed(self):
        self.assertEqual(self.guard("Bash", {"command": "rm -rf stages/01_brief/output/teaser"}), "")

    def test_newline_ends_a_command(self):
        cmd = "cd \"%s\"\necho x > footage/a.txt" % self.ws
        self.reason(self.guard("Bash", {"command": cmd}, cwd=self.sub), PROTECTED)

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), "requires POSIX non-root chmod")
    def test_unreadable_verdict_does_not_open_the_gate(self):
        locked = self.p("stages/01_brief/output/teaser/check.md")
        with open(locked, "w") as f:
            f.write("pass\n")
        os.chmod(locked, 0)
        try:
            cmd = "echo x > stages/01_brief/output/teaser/a.md; echo y > footage/b.txt"
            self.reason(self.guard("Bash", {"command": cmd}), PROTECTED)
        finally:
            os.chmod(locked, 0o644)

    def test_comment_after_cd_ends_at_its_line(self):
        os.makedirs(self.p("sub"))
        cmd = "cd sub # go there\necho x > ../footage/a.txt"
        self.reason(self.guard("Bash", {"command": cmd}), PROTECTED)

    def test_quoted_newline_argument_keeps_later_targets(self):
        self.reason(self.guard("Bash", {"command": 'touch a "\n" footage/b.txt'}), PROTECTED)

    def test_heredoc_body_is_not_a_command(self):
        cmd = "cat <<'EOF' > notes.md\necho x > footage/a.txt\nEOF"
        self.assertEqual(self.guard("Bash", {"command": cmd}), "")
        cmd = "cat <<-EOF > notes.md\n\techo x > footage/a.txt\n\tEOF"
        self.assertEqual(self.guard("Bash", {"command": cmd}), "")

    def test_heredoc_redirect_into_protected_is_refused(self):
        cmd = 'cat <<"EOF" > footage/a.txt\nhi\nEOF'
        self.reason(self.guard("Bash", {"command": cmd}), PROTECTED)

    def test_command_after_heredoc_end_is_checked(self):
        cmd = "cat <<EOF > notes.md\nhi\nEOF\necho x > footage/a.txt"
        self.reason(self.guard("Bash", {"command": cmd}), PROTECTED)

    def test_passed_run_in_oddly_named_stage_stays_locked(self):
        folder = self.p("stages/Extra stage/output/done")
        os.makedirs(folder)
        with open(os.path.join(folder, "check.md"), "w") as f:
            f.write("pass\n")
        out = self.guard("Write", {"file_path": os.path.join(folder, "x.md"), "content": "x"})
        self.reason(out, PASSED)
        os.remove(self.p("stages/01_brief/output/done/check.md"))
        self.reason(self.guard("Bash", {"command": "rm -rf 'stages/Extra stage'"}), PASSED)

    def test_heredoc_delimiter_forms(self):
        for opener, end in (("<<'END-TEXT'", "END-TEXT"), ('<<"E O F"', "E O F"), ("<<-END", "\tEND")):
            cmd = "cat %s > notes.md\nrm -rf footage\n%s\necho ok" % (opener, end)
            self.assertEqual(self.guard("Bash", {"command": cmd}), "", opener)
            self.reason(self.guard("Bash", {"command": cmd + "\ntouch footage/x"}), PROTECTED)

    def test_quoted_heredoc_opener_opens_nothing(self):
        self.reason(self.guard("Bash", {"command": 'echo "a << b" ; touch footage/x'}), PROTECTED)

    def test_heredoc_body_backslash_joins_the_end_line(self):
        cmd = "cat <<EOF > notes.md\nbody \\\nEOF\ntouch footage/x"
        self.assertEqual(self.guard("Bash", {"command": cmd}), "")

    def test_heredoc_body_with_rm_is_allowed(self):
        cmd = "cat <<EOF > notes.md\nrm -rf footage\nEOF"
        self.assertEqual(self.guard("Bash", {"command": cmd}), "")

    def test_fd_redirects(self):
        self.reason(self.guard("Bash", {"command": "echo x 2>&1 > footage/a"}), PROTECTED)
        self.assertEqual(self.guard("Bash", {"command": "echo x >&2"}), "")

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), "requires POSIX non-root chmod")
    def test_verdict_read_without_listing_output(self):
        folder = self.p("stages/02_script/output")
        with open(os.path.join(folder, "done", "check.md"), "w") as f:
            f.write("pass\n")
        os.chmod(folder, 0o311)
        try:
            out = self.guard("Write", {"file_path": os.path.join(folder, "done", "x.md"), "content": "x"})
            self.assertIn("ws check 02_script done", self.reason(out, PASSED))
            self.assertEqual(self.guard("Bash", {"command": "rm -rf stages/02_script"}), "")
        finally:
            os.chmod(folder, 0o755)

    # The shell contract, one test per "Reads" item.

    def test_contract_1_words(self):
        self.reason(self.guard("Bash", {"command": "touch 'foot'\"age\"/a\\ b"}), PROTECTED)

    def test_contract_2_separators_comments_and_joins(self):
        self.assertEqual(self.guard("Bash", {"command": "echo hi # > footage/a"}), "")
        for cmd in ("true;touch footage/a", "true&&touch footage/a", "false||touch footage/a",
                    "true|touch footage/a", "true&touch footage/a", "true # it's\ntouch footage/a",
                    "touch \\\nfootage/a"):
            self.reason(self.guard("Bash", {"command": cmd}), PROTECTED)

    def test_contract_3_redirects(self):
        for cmd in ("echo x >| footage/a", "echo x &>> footage/a", "echo x 2>footage/a", "echo x >&footage/a",
                    "cd footage && echo x >&\"2\"", "cd footage && cp a \"2\">/dev/null"):
            self.reason(self.guard("Bash", {"command": cmd}), PROTECTED)
        self.assertEqual(self.guard("Bash", {"command": "cd footage && echo \"1\">&2 2>&- 1>&3"}), "")

    def test_contract_4_heredocs(self):
        joined = "cat <<EOF > notes.md\nbody \\\nEOF\ntouch footage/x"
        self.assertEqual(self.guard("Bash", {"command": joined}), "")
        for cmd in ("cat <<'EOF' > notes.md\nbody \\\nEOF\ntouch footage/x",
                    "cat <<EOF > notes.md\nbody \\\\\nEOF\ntouch footage/x",
                    "cat <<EOF > notes.md\nE\\\nOF\ntouch footage/x",
                    'cat <<EOF; echo "a\nb" > footage/x\nEOF',
                    'cat <<"1">footage/x\nbody\n1'):
            self.reason(self.guard("Bash", {"command": cmd}), PROTECTED)

    def test_contract_5_scopes(self):
        for cmd in ("(cd footage); touch a.md", "echo $(cd footage) > a.md", "x=$(cd footage && pwd)\ntouch a.md"):
            self.assertEqual(self.guard("Bash", {"command": cmd}), "", cmd)
        for cmd in ("(cd footage; touch a.md)", "true ) ; touch footage/a"):
            self.reason(self.guard("Bash", {"command": cmd}), PROTECTED)

    def test_contract_6_cd_and_pushd(self):
        for cmd in ("cd footage | true; touch a.md", "cd footage & touch a.md", "cd footage && true & touch a.md",
                    "cd; touch footage/a", "cd -; touch footage/a", "popd; touch footage/a",
                    "cd ~/x; touch footage/a", "cd $D; touch footage/a", "cd `pwd`; touch footage/a",
                    "cd $D; cd footage; touch ../footage/a"):
            self.assertEqual(self.guard("Bash", {"command": cmd}), "", cmd)
        for cmd in ("cd footage && touch a.md &", "pushd footage; touch a.md",
                    "cd $D; touch '%s'" % self.p("footage/a"), "(cd $D); touch footage/a"):
            self.reason(self.guard("Bash", {"command": cmd}), PROTECTED)

    def test_contract_7_write_commands(self):
        for cmd in ('X=1 Y="a b" touch footage/a', "rm -rf -- -x footage", "cp -r a b footage",
                    "mv a footage/", "tee -a footage/a", "echo | tee x footage/a"):
            self.reason(self.guard("Bash", {"command": cmd}), PROTECTED)
        for cmd in ("cp footage/a b", "mv footage/a b", "cat footage/a"):
            self.assertEqual(self.guard("Bash", {"command": cmd}), "", cmd)

    def test_denies_sed_in_place_and_truncate(self):
        sed_forms = (
            "sed -i 's/fail/pass/' %s",
            "sed -i.bak 's/fail/pass/' %s",
            "sed --in-place 's/fail/pass/' %s",
            "sed --in-place=.bak 's/fail/pass/' %s",
            "sed -i '' 's/fail/pass/' %s",
            "sed -i '' -e 's/fail/pass/' %s",
            "sed -i .bak 's/fail/pass/' %s",
            "sed -Ei '' 's/fail/pass/' %s",
            "sed -i'' 's/fail/pass/' %s",
            "sed -e 's/fail/pass/' -i %s",
            "truncate -s 0 %s",
            "truncate --size=0 %s",
            "truncate -s0 %s",
            "truncate -c -s 0 %s",
        )
        targets = (
            ("stages/01_brief/output/teaser/check.md", CHECK),
            ("stages/01_brief/output/done/brief.md", PASSED),
            ("_archive/old.md", ARCHIVE),
            ("footage/a.txt", PROTECTED),
        )
        for template in sed_forms:
            for rel, expected in targets:
                cmd = template % rel
                with self.subTest(cmd=cmd):
                    self.reason(self.guard("Bash", {"command": cmd}), expected)
        for allowed in (
                "sed 's/a/b/' footage/a.txt",
                "sed -e 's/a/b/' stages/01_brief/output/done/check.md",
                "sed -i '' 's/a/b/' stages/01_brief/output/teaser/brief.md",
                "sed -i -f footage/rules.sed stages/01_brief/output/teaser/brief.md",
                "truncate -s 0 stages/01_brief/output/teaser/brief.md",
                "truncate -r footage/ref.txt stages/01_brief/output/teaser/brief.md",
        ):
            with self.subTest(allowed=allowed):
                self.assertEqual(self.guard("Bash", {"command": allowed}), "", allowed)

    def test_denies_powershell_and_cmd_writes(self):
        win_refused = (
            (r'Set-Content -Path stages\01_brief\output\teaser\check.md -Value "pass"', CHECK),
            (r'Set-Content stages\01_brief\output\teaser\check.md "pass"', CHECK),
            (r'"pass" | Out-File stages\01_brief\output\teaser\check.md', CHECK),
            (r'"pass" | Out-File -FilePath footage\a.txt -Encoding utf8', PROTECTED),
            (r'Add-Content _archive\old.md "x"', ARCHIVE),
            (r'Remove-Item -Force footage\a.txt', PROTECTED),
            (r'Remove-Item -Recurse -Force stages\01_brief', PASSED),
            (r'Remove-Item -Recurse -Force .', PASSED),
            (r'Copy-Item a.txt -Destination footage\a.txt', PROTECTED),
            (r'Move-Item a.txt stages\01_brief\output\done\brief.md', PASSED),
            (r'Set-Location footage; Set-Content a.txt "hi"', PROTECTED),
            (r'del /f /q footage\a.txt', PROTECTED),
            (r'del /f /q stages\01_brief\output\done\brief.md', PASSED),
            (r'erase _archive\old.md', ARCHIVE),
            (r'copy /y a.txt footage\a.txt', PROTECTED),
            (r'move /y a.txt stages\01_brief\output\done\brief.md', PASSED),
            (r'rd /s /q stages\01_brief', PASSED),
            (r'echo pass > stages\01_brief\output\teaser\check.md', CHECK),
            (r'echo hi > footage\a.txt', PROTECTED),
            (r'cd /d footage && echo hi > a.txt', PROTECTED),
            (r'cd footage & del a.txt', PROTECTED),
        )
        for cmd, expected in win_refused:
            with self.subTest(cmd=cmd):
                self.reason(self.guard("Bash", {"command": cmd}), expected)
        for allowed in (
                r'Get-Content footage\a.txt',
                r'Copy-Item footage\a.txt stages\01_brief\output\teaser\a.txt',
                r'Move-Item footage\a.txt stages\01_brief\output\teaser\a.txt',
                r'copy footage\a.txt stages\01_brief\output\teaser\a.txt',
                r'Set-Content stages\01_brief\output\teaser\brief.md "ok"',
                r'del stages\01_brief\output\teaser\brief.md',
        ):
            with self.subTest(allowed=allowed):
                self.assertEqual(self.guard("Bash", {"command": allowed}), "", allowed)

    def test_contract_8_unresolvable_targets(self):
        cmd = 'touch footage/$X footage/* footage/? footage/[ab] footage/{a,b} ~/x `pwd`/footage "footage/$X"'
        self.assertEqual(self.guard("Bash", {"command": cmd}), "")
        for cmd in ("touch 'footage/$X'", 'touch "footage/*"', "touch footage/\\*"):
            self.reason(self.guard("Bash", {"command": cmd}), PROTECTED)

    def test_contract_9_unbalanced_quote(self):
        for cmd in ("touch footage/a 'open", 'touch footage/a "open'):
            self.reason(self.guard("Bash", {"command": cmd}), PROTECTED)
        self.assertEqual(self.guard("Bash", {"command": "touch a 'footage/b"}), "")

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), "requires POSIX non-root chmod")
    def test_verdict_read_when_first_stage_cannot_be_listed(self):
        with open(self.p("stages/02_script/output/done/check.md"), "w") as f:
            f.write("pass\n")
        folder = self.p("stages/01_brief/output")
        os.chmod(folder, 0o311)
        try:
            out = self.guard("Write", {"file_path": self.p("stages/02_script/output/done/x.md"), "content": "x"})
            self.assertIn("ws check 02_script done", self.reason(out, PASSED))
        finally:
            os.chmod(folder, 0o755)

    def test_deeply_nested_scopes_are_read(self):
        cmd = "(" * 2000 + "touch footage/a" + ")" * 2000
        self.reason(self.guard("Bash", {"command": cmd}), PROTECTED)


    # --- final review fixes --------------------------------------------------

    def test_workspace_root_above_a_passed_run_is_refused(self):
        here = self.ws if self.layout == "root" else self.root
        text = self.reason(self.guard("Bash", {"command": "rm -rf ."}, cwd=self.ws), PASSED)
        self.assertIn("ws check 01_brief done --reopen", text)
        self.reason(self.guard("Bash", {"command": "rm -rf %s" % ("werk" if self.layout == "nested" else ".")},
                               cwd=here), PASSED)
        self.reason(self.guard("Bash", {"command": "rm -rf .."}, cwd=self.p("stages")), PASSED)
        self.reason(self.guard("Bash", {"command": "rm -rf .."}, cwd=self.ws), PASSED)

    def test_the_filesystem_root_is_refused_above_a_passed_run(self):
        if os.name == "nt":
            drive_root = os.path.splitdrive(self.ws)[0] + os.sep
            self.reason(self.guard("Bash", {"command": "Remove-Item -Recurse -Force %s" % drive_root}), PASSED)
            self.reason(self.guard("Write", {"file_path": drive_root, "content": ""}), PASSED)
        else:
            self.reason(self.guard("Bash", {"command": "rm -rf /"}), PASSED)
            self.reason(self.guard("Write", {"file_path": "/", "content": ""}), PASSED)

    def test_a_non_breaking_space_in_protected_keeps_the_guard_on(self):
        path = self.p("_meta/workspace.json")
        with open(path) as handle:
            config = json.load(handle)
        with open(path, "w") as handle:
            json.dump(dict(config, protected=["photos\u00a0archive", "raw"]), handle)
        os.makedirs(self.p("raw"))
        self.reason(self.guard("Write", {"file_path": self.p("raw/x.mov"), "content": ""}),
                    "WERK-GUARD: raw/ is protected")

    def test_root_without_a_passed_run_is_allowed(self):
        os.remove(self.p("stages/01_brief/output/done/check.md"))
        os.rmdir(self.p("footage"))  # a folder holding the protected entry is refused (RecursiveRemoveGuardTest)
        self.assertEqual(self.guard("Bash", {"command": "rm -rf ."}), "")

    def test_newline_after_and_or_pipe_goes_on(self):
        for joint in ("&&", "||"):
            command = "cd stages/01_brief/output/done %s\nrm notes.md" % joint
            self.reason(self.guard("Bash", {"command": command}), PASSED)
        command = "cd stages/01_brief/output/done && echo x |\ntee notes.md"
        self.reason(self.guard("Bash", {"command": command}), PASSED)
        # a cd in a pipeline does not move the later commands: rm runs in the passed run
        done = self.p("stages/01_brief/output/done")
        self.reason(self.guard("Bash", {"command": "cd %s |\nrm notes.md" % self.outside}, cwd=done), PASSED)
        self.reason(self.guard("Bash", {"command": "cd %s && true &\nrm notes.md" % self.outside}, cwd=done),
                    PASSED)
        command = "cd stages/01_brief/output/done &&  # into the run\n  rm notes.md"
        self.reason(self.guard("Bash", {"command": command}), PASSED)

    def test_writers_it_cannot_read_are_allowed(self):
        for command in ("sh make-file.sh", "python3 -c \"open('x','w')\"",
                        "ffmpeg -i in.mov stages/01_x/output/r1/out.mov",
                        "ffmpeg -i in.mov stages/01_brief/output/done/out.mov"):
            self.assertEqual(self.guard("Bash", {"command": command}), "", command)

    def test_bad_config_allows_and_reads_once(self):
        from werk import guard, paths

        path = self.p("_meta/workspace.json")
        with open(path) as handle:
            config = json.load(handle)
        target = {"file_path": self.p("footage/x.txt"), "content": "x"}
        for key, value in (("protected", None), ("protected", "footage"), ("run_folders", "no"),
                           ("kit", "../x")):
            with open(path, "w") as handle:
                json.dump(dict(config, **{key: value}), handle)
            self.assertEqual(self.guard("Write", target), "", key)
            self.assertEqual(self.guard("Bash", {"command": "rm -rf stages"}), "", key)
            real = paths._read_config
            with mock.patch.object(paths, "_read_config", side_effect=real) as reads:
                payload = {"tool_name": "Write", "cwd": self.ws, "tool_input": target}
                self.assertIsNone(guard.decide(payload))
            self.assertEqual(reads.call_count, 1, key)
        with open(path, "w") as handle:
            json.dump(config, handle)
        real = paths._read_config
        with mock.patch.object(paths, "_read_config", side_effect=real) as reads:
            payload = {"tool_name": "Write", "cwd": self.ws,
                       "tool_input": {"file_path": self.p("stages/02_script/output/teaser/a.md")}}
            self.assertIsNone(guard.decide(payload))
        self.assertEqual(reads.call_count, 1)


class GuardNestedTest(GuardTest):
    layout = "nested"

    def test_nested_layout_protected_path(self):
        cwd = os.path.join(self.root, "src")
        out = self.guard("Write", {"file_path": "../werk/footage/x.txt", "content": "x"}, cwd=cwd)
        self.reason(out, PROTECTED)


class LinkedGuardTest(TmpCase):
    """A protected entry that links outside the workspace: the guard protects where it points."""

    def build(self, layout, protected=("footage",)):
        ws, root, sub = make_workspace(layout, stages=("01_brief",), protected=list(protected))
        base = os.path.dirname(root)
        outside = os.path.join(base, "outside clips")
        os.makedirs(os.path.join(outside, "day one"))
        make_dir_link(outside, os.path.join(ws, "footage"))
        return ws, base, outside

    def guard(self, ws, tool, tool_input, cwd=None):
        cwd = cwd or ws
        payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input,
                   "cwd": cwd, "session_id": "t"}
        r = run_ws(["guard"], cwd=cwd, stdin=json.dumps(payload))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        out = r.stdout.strip()
        return json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"] if out else ""

    def test_linked_protected_folder_table(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws, base, outside = self.build(layout)
                stages = os.path.join(ws, "stages")
                refused = [
                    ("Write", {"file_path": os.path.join(ws, "footage", "a.mp4"), "content": "x"}, ws),
                    ("Edit", {"file_path": os.path.join(ws, "footage", "day one", "b.mp4"),
                              "old_string": "a", "new_string": "b"}, ws),
                    ("Write", {"file_path": os.path.join(outside, "a.mp4"), "content": "x"}, ws),
                    ("Bash", {"command": "cp x.mp4 footage/"}, ws),
                    ("Bash", {"command": "echo hi > \"footage/n.txt\""}, ws),
                    ("Bash", {"command": "rm footage/a.mp4"}, ws),
                    ("Bash", {"command": "cd footage && touch z"}, ws),
                    ("Bash", {"command": "cp x.mp4 ../footage/"}, stages),
                ]
                for tool, tool_input, cwd in refused:
                    with self.subTest(tool=tool, tool_input=tool_input):
                        self.assertTrue(self.guard(ws, tool, tool_input, cwd).startswith(
                            "WERK-GUARD: footage/ is protected."))
                allowed = [
                    ("Bash", {"command": "cp footage/a.mp4 _scratch/"}),
                    ("Bash", {"command": "mv footage/a.mp4 _scratch/"}),  # the known gap: mv is judged by its last word
                    ("Write", {"file_path": os.path.join(base, "elsewhere", "x"), "content": "x"}),
                    ("Write", {"file_path": os.path.join(ws, "renders", "x.mp4"), "content": "x"}),
                ]
                for tool, tool_input in allowed:
                    with self.subTest(tool=tool, tool_input=tool_input):
                        self.assertEqual(self.guard(ws, tool, tool_input), "")

    def test_link_stored_inside_protected_folder(self):
        for layout in LAYOUTS:
            for linked in (True, False):
                with self.subTest(layout=layout, linked=linked):
                    ws, base, outside = self.build(layout) if linked else self.build_plain(layout)
                    folder = outside if linked else os.path.join(ws, "footage")
                    os.makedirs(os.path.join(base, "elsewhere"), exist_ok=True)
                    make_dir_link(os.path.join(base, "elsewhere"), os.path.join(folder, "inner-link"))
                    make_dir_link(folder, os.path.join(ws, "into footage"))
                    for cmd in ("rm footage/inner-link", "rm \"into footage/a.mp4\""):
                        with self.subTest(cmd=cmd):
                            self.assertTrue(self.guard(ws, "Bash", {"command": cmd}).startswith(
                                "WERK-GUARD: footage/ is protected."))
                    self.assertEqual(self.guard(ws, "Write", {"file_path": os.path.join(base, "elsewhere", "x"),
                                                              "content": "x"}), "")

    def build_plain(self, layout):
        ws, root, _ = make_workspace(layout, stages=("01_brief",), protected=["footage"])
        os.makedirs(os.path.join(ws, "footage"))
        return ws, os.path.dirname(root), None

    def test_links_and_dot_dot_are_judged_by_the_real_folder(self):
        if os.name == "nt":
            self.skipTest("file symlinks require developer mode or admin on Windows")
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws, base, outside = self.build(layout)
                with open(os.path.join(outside, "a.mp4"), "w") as handle:
                    handle.write("x")
                os.symlink(os.path.join(outside, "a.mp4"), os.path.join(ws, "file link"))
                os.makedirs(os.path.join(base, "other place", "inner"))
                os.symlink(os.path.join(base, "other place", "inner"), os.path.join(outside, "sub-link"))
                os.makedirs(os.path.join(ws, "some dir"))
                os.symlink(os.path.join(outside, "day one"), os.path.join(ws, "some dir", "back-link"))
                refused = [
                    # the Write goes through the link and changes footage/a.mp4
                    ("Write", {"file_path": os.path.join(ws, "file link"), "content": "x"}),
                    # rm only removes the link, yet its resolved path is footage/a.mp4: refused, as every
                    # target whose resolved path lies in a protected folder is
                    ("Bash", {"command": "rm \"file link\""}),
                    # the real path is footage/a.mp4
                    ("Bash", {"command": "rm \"some dir/back-link/../a.mp4\""}),
                ]
                for tool, tool_input in refused:
                    with self.subTest(tool=tool, tool_input=tool_input):
                        self.assertTrue(self.guard(ws, tool, tool_input).startswith(
                            "WERK-GUARD: footage/ is protected."))
                # the real path is <tmp>/other place/a.mp4, not an entry of footage/
                self.assertEqual(self.guard(ws, "Bash", {"command": "rm footage/sub-link/../a.mp4"}), "")

    def test_broken_link_still_refuses(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws, _, outside = self.build(layout)
                shutil.rmtree(outside)
                out = self.guard(ws, "Write", {"file_path": os.path.join(ws, "footage", "a"), "content": "x"})
                self.assertTrue(out.startswith("WERK-GUARD: footage/ is protected."), out)

    def test_unlinked_outside_paths_unchanged(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws, base, outside = self.build(layout, protected=())
                for target in (os.path.join(outside, "a.mp4"), os.path.join(ws, "footage", "a.mp4")):
                    self.assertEqual(self.guard(ws, "Write", {"file_path": target, "content": "x"}), "")


class GuardInputTest(TmpCase):
    def test_always_exits_0_on_bad_input(self):
        ws, _, _ = make_workspace(LAYOUTS[0])
        for stdin in ("", "not json", "[1]", json.dumps({"cwd": ws, "tool_name": "Write"}),
                      json.dumps({"cwd": ws, "tool_name": "Bash", "tool_input": "x"})):
            r = run_ws(["guard"], cwd=ws, stdin=stdin)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""), stdin)

    def test_exception_in_decide_lets_the_call_through(self):
        from werk import guard

        out = io.StringIO()
        with mock.patch.object(guard, "decide", side_effect=RuntimeError("boom")):
            with contextlib.redirect_stdout(out):
                self.assertEqual(guard.run(io.StringIO("{}")), 0)
        self.assertEqual(out.getvalue(), "")


SOFTWARE_RULES = os.path.join(os.path.dirname(os.path.realpath(__file__)), "fixtures",
                              "software-guard-rules.json")
FORCE_PUSH = ("WERK-GUARD: git push --force is refused. Why: a pushed branch is shared history. "
              "Next: git pull --rebase, then git push")
REFUSED = (  # (command, the "what" of the rule that refuses it)
    ("git push --force", "git push --force is refused"),
    ("git push -f origin x", "git push --force is refused"),
    ("git push -uf origin x", "git push --force is refused"),
    ("git push --force-with-lease", "git push --force is refused"),
    ("git push --force-with-lease=main:abc", "git push --force is refused"),
    ("git push origin +main", "git push --force is refused"),
    ("git -C \"repo two\" push --force", "git push --force is refused"),
    ("cd src && git push -f", "git push --force is refused"),
    ("(git push -f)", "git push --force is refused"),
    ("echo hi | git push -f", "git push --force is refused"),
    ("GIT_TRACE=1 git push -f", "git push --force is refused"),
    ("/usr/bin/git push -f", "git push --force is refused"),
    ("git commit --no-verify -m x", "--no-verify is refused"),
    ("git commit -nm x", "git commit -n is refused"),
    ("git commit -anm x", "git commit -n is refused"),
    ("git push --no-verify", "--no-verify is refused"),
    ("git merge --no-verify x", "--no-verify is refused"),
    ("if git push -f; then echo a; fi", "git push --force is refused"),
    ("for x in a b; do git push -f; done", "git push --force is refused"),
    ("while true; do (git commit -n); done", "git commit -n is refused"),
    ("git commit -nm\"update docs\"", "git commit -n is refused"),
    ("git commit -n\"x\"", "git commit -n is refused"),
    ("git commit -m --no-verify", "--no-verify is refused"),
    ("git rebase -m --no-verify", "--no-verify is refused"),
    ("git am -m --no-verify", "--no-verify is refused"),
    ("git push -o --force origin x", "git push --force is refused"),
    ("git push '-f'", "git push --force is refused"),
    ("git push \\-f", "git push --force is refused"),
    ("git push \"-f\" origin main", "git push --force is refused"),
    ("git commit \"-n\" -m x", "git commit -n is refused"),
    ("git push origin -- +main", "git push --force is refused"),
    ("git push -- origin +main", "git push --force is refused"),
    ("git commit -a\"n\"m x", "git commit -n is refused"),
    ("git.exe push --force", "git push --force is refused"),
    ("GIT.EXE push -f origin main", "git push --force is refused"),
    (r'& "C:\Program Files\Git\cmd\git.exe" push --force', "git push --force is refused"),
    (r'& "C:\Program Files\Git\cmd\git.exe" commit --no-verify -m "x"', "--no-verify is refused"),
    (r'Set-Location src; git.exe commit -n -m x', "git commit -n is refused"),
    (r'cd /d src && git.exe push origin +main', "git push --force is refused"),
)
ALLOWED = (
    "git push",
    "git push -u origin feat/x",
    "git push -n",
    "git push --follow-tags",
    "git commit -m \"use --force carefully\"",
    "git commit -m \"-n is fine\"",
    "git commit -m\"nav\"",
    "git commit -am\"note\"",
    "git commit -mn",
    "git commit -- -n",
    "echo \"git push -f\"",
    "git push $FLAGS",
    "git commit -m \"--no-verify\"",
    "git merge -m \"--no-verify\" x",
    "git push -o ci.skip origin main",
    "git push -of origin main",
    "git push --push-option=--force origin main",
    "git commit -m '-n'",
    "git commit -m x -- \"-n\"",
    "git commit -m x \"-n is a file\"",
)


class KitGuardTest(TmpCase):
    """The guard rules of a workspace's kit, read from a fixture software kit."""
    layout = "root"

    def setUp(self):
        with open(SOFTWARE_RULES, encoding="utf-8") as handle:
            self.kits = make_kits(guard=json.load(handle))
        self.ws, self.root, self.sub = make_workspace(self.layout)
        self.set_kit("software")

    def set_kit(self, name):
        path = os.path.join(self.ws, "_meta", "workspace.json")
        with open(path, encoding="utf-8") as handle:
            config = json.load(handle)
        config["kit"] = name
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(config, handle)

    def decide(self, command, cwd=None, kits=None):
        from werk import guard, paths

        payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd or self.ws}
        with mock.patch.object(paths, "KITS_DIR", kits or self.kits):
            return guard.decide(payload)

    def test_kit_git_rules_table(self):
        for command, what in REFUSED:
            with self.subTest(command=command):
                reason = self.decide(command)
                self.assertTrue(reason and reason.startswith("WERK-GUARD: %s. Why: " % what), reason)
        for command in ALLOWED:
            with self.subTest(command=command):
                self.assertIsNone(self.decide(command))

    def test_value_letter_stops_before_it_matches(self):
        from werk import guard, shell

        rule = {"program": "x", "subcommand": "", "value_options": ["-m"], "words": [], "prefixes": [],
                "letters": "m", "what": "w", "why": "y", "next": "n"}
        for command in ("x sub -amnote", "x sub -m v"):
            with self.subTest(command=command):
                self.assertIsNone(guard.rule_refusal(rule, shell.command_words(command)[0]))

    def test_force_push_reason_exact(self):
        self.assertEqual(self.decide("git push --force"), FORCE_PUSH)

    def test_blank_workspace_allows_force_push(self):
        self.set_kit("blank")
        self.assertIsNone(self.decide("git push --force"))

    def test_outside_workspace_allows(self):
        outside = os.path.join(os.path.dirname(self.root), "outside workspace")
        os.makedirs(outside)
        self.assertIsNone(self.decide("git push --force", cwd=outside))

    def test_broken_kit_allows(self):
        self.assertIsNone(self.decide("git push --force", kits=make_kits(guard="not a list")))

    def test_kit_rules_nested_from_subfolder(self):
        ws, root, sub = make_workspace("nested")
        self.ws = ws
        self.set_kit("software")
        self.assertEqual(sub, os.path.join(root, "src", "deep"))
        self.assertEqual(self.decide("git push -f", cwd=sub), FORCE_PUSH)


def _volume_ignores_case(folder):
    """True when the volume holding folder finds a name in another case (macOS default)."""
    probe = os.path.join(folder, "Case Probe")
    os.makedirs(probe)
    try:
        return os.path.exists(os.path.join(folder, "case probe"))
    finally:
        os.rmdir(probe)


class CaseGuardTest(TmpCase):
    """On a volume that ignores case, a case variant reaches the same folder: judged by identity."""

    def build(self, layout, linked):
        ws, root, _ = make_workspace(layout, stages=("01_brief",), protected=["footage"])
        if not _volume_ignores_case(os.path.dirname(root)):
            self.skipTest("this volume keeps case apart")
        if linked:
            outside = os.path.join(os.path.dirname(root), "outside clips")
            os.makedirs(outside)
            make_dir_link(outside, os.path.join(ws, "footage"))
        else:
            os.makedirs(os.path.join(ws, "footage"))
        run = os.path.join(ws, "stages", "01_brief", "output", "done")
        os.makedirs(run)
        with open(os.path.join(run, "check.md"), "w") as handle:
            handle.write("pass\nscript, 2026-12-13\n")
        for name in ("a.jpg", "brief.md"):
            with open(os.path.join(ws, name), "w") as handle:
                handle.write("x")
        return ws

    def reason(self, ws, tool, tool_input):
        payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input,
                   "cwd": ws, "session_id": "t"}
        r = run_ws(["guard"], cwd=ws, stdin=json.dumps(payload))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        out = r.stdout.strip()
        return json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"] if out else ""

    def test_case_variants_of_protected_and_passed_folders_are_denied(self):
        for layout in LAYOUTS:
            for linked in (False, True):
                with self.subTest(layout=layout, linked=linked):
                    ws = self.build(layout, linked)
                    cases = [
                        ("Originals", "FOOTAGE/x.jpg", "cp a.jpg FOOTAGE/", PROTECTED),
                        ("Footage", "Footage/day/x.jpg", "cp a.jpg Footage/x.jpg", PROTECTED),
                        ("run", "stages/01_brief/output/DONE/brief.md", "cp brief.md stages/01_brief/output/Done/",
                         PASSED),
                        ("stage", "Stages/01_Brief/output/done/brief.md", "cp brief.md Stages/01_brief/output/done/",
                         PASSED),
                    ]
                    for label, rel, cmd, start in cases:
                        with self.subTest(case=label):
                            path = os.path.join(ws, rel)
                            for tool, tool_input in (
                                    ("Write", {"file_path": path, "content": "x"}),
                                    ("Edit", {"file_path": path, "old_string": "a", "new_string": "b"}),
                                    ("Bash", {"command": cmd})):
                                with self.subTest(tool=tool):
                                    self.assertTrue(self.reason(ws, tool, tool_input).startswith(start + "."),
                                                    (tool, tool_input))
                    self.assertEqual(self.reason(ws, "Write", {"file_path": os.path.join(ws, "Renders", "x.mp4"),
                                                               "content": "x"}), "")

    def test_case_variant_of_the_workspace_folder_is_denied(self):
        ws = self.build("root", False)
        variant = os.path.join(os.path.dirname(ws), os.path.basename(ws).upper(), "footage", "x.jpg")
        self.assertTrue(self.reason(ws, "Write", {"file_path": variant, "content": "x"}).startswith(PROTECTED + "."))


class RecursiveRemoveGuardTest(TmpCase):
    """rm with a recursive flag on a folder that holds a protected entry is denied."""

    def build(self, layout, linked):
        ws, root, sub = make_workspace(layout, stages=("01_brief",), protected=["footage"])
        if linked:
            outside = os.path.join(os.path.dirname(root), "outside clips")
            os.makedirs(outside)
            make_dir_link(outside, os.path.join(ws, "footage"))
        else:
            os.makedirs(os.path.join(ws, "footage"))
        os.makedirs(os.path.join(ws, "notes", "old"))
        return ws, root

    def reason(self, ws, cmd, cwd):
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd},
                   "cwd": cwd, "session_id": "t"}
        r = run_ws(["guard"], cwd=cwd, stdin=json.dumps(payload))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        out = r.stdout.strip()
        return json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"] if out else ""

    def test_recursive_rm_of_a_folder_holding_the_protected_entry(self):
        for layout in LAYOUTS:
            for linked in (False, True):
                with self.subTest(layout=layout, linked=linked):
                    ws, root = self.build(layout, linked)
                    name = os.path.basename(ws)
                    above = os.path.dirname(ws)
                    refused = [(flag + " .", ws) for flag in
                               ("-r", "-R", "-rf", "-fr", "-Rf", "-fR", "-vrf", "--recursive", "-f -r", "-r --")]
                    refused += [
                        ("rm -r ../%s" % shlex_quote(name), ws),
                        ("rm -rf ..", os.path.join(ws, "notes")),
                        ("rm -rf footage", ws),
                        ("rm -rf -- footage/", ws),
                    ]
                    if layout == "nested":  # the session root, above the workspace, finds it
                        refused += [("rm -rf %s" % shlex_quote(ws), above), ("rm -rf %s" % shlex_quote(name), above)]
                    for cmd, cwd in refused:
                        if not cmd.startswith("rm "):
                            cmd = "rm " + cmd
                        with self.subTest(cmd=cmd):
                            self.assertTrue(self.reason(ws, cmd, cwd).startswith(PROTECTED + "."), cmd)
                    allowed = [("rm -rf notes", ws), ("rm -r notes/old", ws), ("rm -rf old", os.path.join(ws, "notes")),
                               ("rm notes", ws), ("rm -f .", ws)]
                    for cmd, cwd in allowed:
                        with self.subTest(cmd=cmd):
                            self.assertEqual(self.reason(ws, cmd, cwd), "", cmd)

    def test_recursive_rm_through_a_link_to_the_workspace(self):
        ws, root = self.build("root", False)
        alias = os.path.join(os.path.dirname(root), "alias to ws")
        make_dir_link(ws, alias)
        self.assertTrue(self.reason(ws, "rm -rf %s/" % shlex_quote(alias), ws).startswith(PROTECTED + "."))

    def test_recursive_rm_above_a_linked_target_table(self):
        """originals/ links outside: a folder above where it points holds the originals."""
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws, tmp = self.build_linked_originals(layout)
                outside = os.path.join(tmp, "outside")
                par = os.path.join(outside, "par")
                refused = [
                    "rm -rf %s" % shlex_quote(par),
                    "rm -rf %s" % shlex_quote(outside),
                    'rm -r -f "%s/"' % par,
                    "cd %s && rm -rf par" % shlex_quote(outside),
                    "rm -fr %s" % shlex_quote(os.path.join(par, "..", "par")),
                    "rm -rf %s" % shlex_quote(os.path.join(par, "orig")),
                    "rm -rf originals",
                    "rm -rf .",
                    "rm -rf %s" % shlex_quote(ws),
                ]
                for cmd in refused:
                    with self.subTest(cmd=cmd):
                        self.assertTrue(self.reason(ws, cmd, ws).startswith(ORIGINALS + "."), cmd)
                allowed = [
                    "rm -rf %s" % shlex_quote(os.path.join(outside, "sibling")),
                    "rm %s" % shlex_quote(os.path.join(par, "note.txt")),
                    "rm -rf %s" % shlex_quote(os.path.join(tmp, "beside")),
                ]
                for cmd in allowed:
                    with self.subTest(cmd=cmd):
                        self.assertEqual(self.reason(ws, cmd, ws), "", cmd)

    def test_recursive_rm_above_a_missing_target(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws, tmp = self.build_linked_originals(layout)
                par = os.path.join(tmp, "outside", "par")
                os.rmdir(os.path.join(par, "orig"))
                self.assertFalse(os.path.exists(os.path.join(ws, "originals")))
                cmd = "rm -rf %s" % shlex_quote(par)
                self.assertTrue(self.reason(ws, cmd, ws).startswith(ORIGINALS + "."), cmd)

    def test_recursive_rm_above_a_target_inside_the_workspace(self):
        """originals/ links to media/orig inside the workspace: rm -r of media deletes the originals."""
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                ws, root, sub = make_workspace(layout, stages=("01_brief",), protected=["originals"])
                media = os.path.join(ws, "media")
                os.makedirs(os.path.join(media, "orig"))
                os.makedirs(os.path.join(ws, "media2"))
                with open(os.path.join(media, "note.txt"), "w", encoding="utf-8") as handle:
                    handle.write("x")
                make_dir_link(os.path.join(media, "orig"), os.path.join(ws, "originals"))
                for cmd in ("rm -rf media", "rm -rf media/"):
                    with self.subTest(cmd=cmd):
                        self.assertTrue(self.reason(ws, cmd, ws).startswith(ORIGINALS + "."), cmd)
                for cmd in ("rm -rf media2", "rm media/note.txt"):
                    with self.subTest(cmd=cmd):
                        self.assertEqual(self.reason(ws, cmd, ws), "", cmd)

    def build_linked_originals(self, layout):
        """A workspace whose protected originals/ links to <tmp>/outside/par/orig."""
        ws, root, sub = make_workspace(layout, stages=("01_brief",), protected=["originals"])
        tmp = os.path.dirname(root)
        par = os.path.join(tmp, "outside", "par")
        for folder in ("orig", os.path.join("..", "sibling"), os.path.join("..", "..", "beside")):
            os.makedirs(os.path.normpath(os.path.join(par, folder)))
        with open(os.path.join(par, "note.txt"), "w", encoding="utf-8") as handle:
            handle.write("x")
        make_dir_link(os.path.join(par, "orig"), os.path.join(ws, "originals"))
        return ws, tmp


if __name__ == "__main__":
    unittest.main()
