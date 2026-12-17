import os
import unittest

import helpers  # noqa: F401  (puts the plugin lib folder on sys.path)
from werk import shell


class LexTest(unittest.TestCase):
    def lex(self, text):
        return shell.lex(text)

    def test_words_and_operators(self):
        self.assertEqual(self.lex("a 'b c' \"d\"e && f;g | h & i || j\nk"),
                         [("word", "a"), ("word", "b c"), ("word", "de"), ("op", "&&"), ("word", "f"),
                          ("op", ";"), ("word", "g"), ("op", "|"), ("word", "h"), ("op", "&"),
                          ("word", "i"), ("op", "||"), ("word", "j"), ("op", "\n"), ("word", "k")])

    def test_quotes_hide_operators_comments_and_newlines(self):
        self.assertEqual(self.lex("echo 'a;b # c\nd << e'"), [("word", "echo"), ("word", "a;b # c\nd << e")])

    def test_newline_after_and_or_pipe_continues(self):
        for joint in ("&&", "||", "|"):
            self.assertEqual(self.lex("a %s\nb" % joint), [("word", "a"), ("op", joint), ("word", "b")])
        self.assertEqual(self.lex("a &&\n\n# note\nb"), [("word", "a"), ("op", "&&"), ("word", "b")])
        self.assertEqual(self.lex("a ;\nb"), [("word", "a"), ("op", ";"), ("op", "\n"), ("word", "b")])
        self.assertEqual(self.lex("cat <<E |\nbody\nE\nwc"),
                         [("word", "cat"), ("op", "|"), ("word", "wc")])

    def test_comment_ends_at_newline(self):
        self.assertEqual(self.lex("cd x # it's\nls"), [("word", "cd"), ("word", "x"), ("op", "\n"), ("word", "ls")])
        self.assertEqual(self.lex("a#b"), [("word", "a#b")])

    def test_backslash_newline_joins(self):
        self.assertEqual(self.lex("ec\\\nho \"a\\\nb\""), [("word", "echo"), ("word", "ab")])

    def test_heredoc_body_is_raw(self):
        self.assertEqual(self.lex("cat <<'E-1' <<-F >o\nx 'y \\\nE-1\n\tF\nls"),
                         [("word", "cat"), ("op", ">"), ("word", "o"), ("op", "\n"), ("word", "ls")])

    def test_heredoc_without_end_eats_the_rest(self):
        self.assertEqual(self.lex("cat <<EOF\ntouch x"), [("word", "cat"), ("op", "\n")])

    def test_redirects(self):
        self.assertEqual(self.lex("a 2>e >>f &>g >&2 2>&- 1>&3"),
                         [("word", "a"), ("op", ">"), ("word", "e"), ("op", ">>"), ("word", "f"),
                          ("op", ">"), ("word", "g")])

    def test_unbalanced_quote_stops(self):
        self.assertEqual(self.lex("echo ok 'open"), [("word", "echo"), ("word", "ok")])

    def test_newline_inside_quotes_stays_in_the_word(self):
        self.assertEqual(shell.bash_targets("echo x > 'a\nb'", "/w"), [("a\nb", "/w")])


def words(tokens):
    return [t[1] for t in tokens if t[0] == "word"]


def targets(cmd):
    """The targets of cmd as full paths, with /w as the session folder."""
    return [os.path.normpath(os.path.join(base, path)).replace("\\", "/") for path, base in shell.bash_targets(cmd, "/w")]


class ContractLexTest(unittest.TestCase):
    """Token level, one class of cases per "Reads" item of the shell contract."""

    def test_1_word_knows_if_it_was_quoted(self):
        toks = shell.lex("a 'b' \"c\" d\\ e f\"g\" ''")
        self.assertEqual(words(toks), ["a", "b", "c", "d e", "fg", ""])
        self.assertEqual([w.quoted for w in words(toks)], [False, True, True, True, True, True])

    def test_2_comment_only_at_word_start_and_pipe_amp(self):
        self.assertEqual(shell.lex("a #b\nc"), [("word", "a"), ("op", "\n"), ("word", "c")])
        self.assertEqual(shell.lex("a;#b"), [("word", "a"), ("op", ";")])
        self.assertEqual(shell.lex("a |& b"), [("word", "a"), ("op", "|"), ("word", "b")])

    def test_3_redirect_forms(self):
        self.assertEqual(shell.lex("a >|b &>>c >&d 2>e 12>>f"),
                         [("word", "a"), ("op", ">"), ("word", "b"), ("op", ">>"), ("word", "c"),
                          ("op", ">"), ("word", "d"), ("op", ">"), ("word", "e"), ("op", ">>"), ("word", "f")])

    def test_3_quoted_digits_are_words(self):
        self.assertEqual(shell.lex('a "2">b >&"3" \\4>c >& -'),
                         [("word", "a"), ("word", "2"), ("op", ">"), ("word", "b"), ("op", ">"), ("word", "3"),
                          ("word", "4"), ("op", ">"), ("word", "c")])
        self.assertEqual(targets('cp a "2">log'), ["/w/log", "/w/2"])

    def test_4_unquoted_delimiter_joins_backslash_newline(self):
        self.assertEqual(shell.lex("cat <<EOF\nbody \\\nEOF\ntouch x"), [("word", "cat"), ("op", "\n")])
        self.assertEqual(shell.lex("cat <<EOF\nE\\\nOF\nls"), [("word", "cat"), ("op", "\n"), ("word", "ls")])
        self.assertEqual(shell.lex("cat <<-EOF\n\tE\\\nOF\nls"), [("word", "cat"), ("op", "\n"), ("word", "ls")])

    def test_4_even_backslashes_do_not_join(self):
        self.assertEqual(shell.lex("cat <<EOF\nbody \\\\\nEOF\nls"), [("word", "cat"), ("op", "\n"), ("word", "ls")])

    def test_4_quoted_delimiter_body_is_raw(self):
        for opener in ("<<'EOF'", '<<"EOF"', "<<\\EOF", "<<E'O'F"):
            self.assertEqual(shell.lex("cat %s\nbody \\\nEOF\nls" % opener),
                             [("word", "cat"), ("op", "\n"), ("word", "ls")], opener)

    def test_4_body_starts_after_the_next_unquoted_newline(self):
        self.assertEqual(shell.lex('cat <<EOF; echo "a\nb"\nEOF\nls'),
                         [("word", "cat"), ("op", ";"), ("word", "echo"), ("word", "a\nb"), ("op", "\n"),
                          ("word", "ls")])
        self.assertEqual(shell.lex("cat <<EOF \\\n>f\nx\nEOF"), [("word", "cat"), ("op", ">"), ("word", "f"), ("op", "\n")])

    def test_4_quoted_numeric_delimiter(self):
        self.assertEqual(shell.lex('cat <<"1">f\nx\n1\nls'),
                         [("word", "cat"), ("op", ">"), ("word", "f"), ("op", "\n"), ("word", "ls")])

    def test_5_scopes(self):
        toks = shell.lex("a $(b)c (d) e)")
        self.assertEqual(toks, [("word", "a"), ("op", "$("), ("word", "b"), ("op", ")"), ("word", "c"),
                                ("op", "("), ("word", "d"), ("op", ")"), ("word", "e")])
        self.assertTrue(toks[4][1].unresolved)
        self.assertEqual(shell.lex("a ) b"), [("word", "a"), ("word", "b")])
        self.assertEqual(shell.lex('a "$(b)"'), [("word", "a"), ("word", "$(b)")])

    def test_8_unresolved_flags(self):
        toks = words(shell.lex("$a `b` c* d? [e] {f} ~g \"$h\" '$i' \"j*\" \\*k \"~l\" m~"))
        self.assertEqual([w.unresolved for w in toks],
                         [True, True, True, True, True, True, True, True, False, False, False, False, False])

    def test_9_unbalanced_double_quote(self):
        self.assertEqual(shell.lex('a b "c'), [("word", "a"), ("word", "b")])


class ContractTargetTest(unittest.TestCase):
    """What bash_targets finds, per "Reads" item of the shell contract."""

    def test_2_comments_and_separators(self):
        self.assertEqual(targets("echo a # > x\ntouch y"), ["/w/y"])
        self.assertEqual(targets("true;touch a&&touch b||touch c|touch d&touch e"),
                         ["/w/a", "/w/b", "/w/c", "/w/d", "/w/e"])

    def test_3_fd_dups_and_redirect_on_a_scope(self):
        self.assertEqual(targets("echo x >&2 2>&- 1>&3 >&f"), ["/w/f"])
        self.assertEqual(targets("(cd s; echo) > f"), ["/w/f"])

    def test_4_heredoc_body_is_not_read(self):
        self.assertEqual(targets("cat <<EOF > a\ntouch b\nEOF\ntouch c"), ["/w/a", "/w/c"])
        self.assertEqual(targets("cat <<EOF > a\nx \\\nEOF\ntouch c"), ["/w/a"])

    def test_5_scope_keeps_cd_inside(self):
        self.assertEqual(targets("(cd s; touch a); touch b"), ["/w/s/a", "/w/b"])
        self.assertEqual(targets("touch $(cd s; touch a)b c"), ["/w/s/a", "/w/c"])
        self.assertEqual(targets("x=$(cd s && pwd)\ntouch a"), ["/w/a"])
        self.assertEqual(targets("true ) ; touch a"), ["/w/a"])
        self.assertEqual(targets("(cd s; touch a"), ["/w/s/a"])

    def test_6_cd_in_pipeline_or_background_changes_nothing(self):
        self.assertEqual(targets("cd s | touch a; touch b"), ["/w/a", "/w/b"])
        self.assertEqual(targets("true | cd s; touch b"), ["/w/b"])
        self.assertEqual(targets("cd s & touch a"), ["/w/a"])
        self.assertEqual(targets("cd s && touch a & touch b"), ["/w/s/a", "/w/b"])

    def test_6_cd_and_pushd(self):
        self.assertEqual(targets("cd s && touch a"), ["/w/s/a"])
        self.assertEqual(targets("cd -P s; cd ..; cd t/u/..; touch a"), ["/w/t/a"])
        self.assertEqual(targets("pushd s; touch a"), ["/w/s/a"])
        self.assertEqual(targets("X=1 cd s; touch a"), ["/w/s/a"])
        self.assertEqual(targets("cd s > f; touch a"), ["/w/f", "/w/s/a"])

    def test_6_unknown_folder(self):
        for cd in ("cd", "cd -", "popd", "cd ~/x", "cd ~", "cd $D", "cd \"$D\"", "cd '$D'", "cd `x`", "cd a*",
                   "pushd", "pushd +1"):
            self.assertEqual(targets("%s; touch a /b; cd s; touch c" % cd), ["/b"], cd)
        self.assertEqual(targets("(cd $D); touch a"), ["/w/a"])
        self.assertEqual(targets("cd $D; cd /x; touch a"), ["/x/a"])

    def test_7_write_commands(self):
        self.assertEqual(targets('X=1 Y="a b" touch a'), ["/w/a"])
        self.assertEqual(targets("'X=1' touch a"), [])
        self.assertEqual(targets("rm -rf -- -x b"), ["/w/-x", "/w/b"])
        self.assertEqual(targets("cp -r a b c; mv -f d e; mv x; cp"), ["/w/c", "/w/e"])
        self.assertEqual(targets("tee -a a b; /bin/rm c; echo d"), ["/w/a", "/w/b", "/w/c"])
        self.assertEqual(targets("if true; then rm a; fi; ! touch b"), ["/w/a", "/w/b"])

    def test_7_sed_in_place_and_truncate(self):
        self.assertEqual(targets("sed -i 's/a/b/' a"), ["/w/a"])
        self.assertEqual(targets("sed -i.bak 's/a/b/' a b"), ["/w/a", "/w/b"])
        self.assertEqual(targets("sed --in-place 's/a/b/' a"), ["/w/a"])
        self.assertEqual(targets("sed --in-place=.bak 's/a/b/' a"), ["/w/a"])
        self.assertEqual(targets("sed -i '' 's/a/b/' a"), ["/w/a"])
        self.assertEqual(targets("sed -i '' -e 's/a/b/' a"), ["/w/a"])
        self.assertEqual(targets("sed -i -e 's/a/b/' a"), ["/w/a"])
        self.assertEqual(targets("sed -e 's/a/b/' -i '' a"), ["/w/a"])
        self.assertEqual(targets("sed -e 's/a/b/' -i a"), ["/w/a"])
        self.assertEqual(targets("sed -Ei '' 's/a/b/' a"), ["/w/a"])
        self.assertEqual(targets("sed -i'' 's/a/b/' a"), ["/w/a"])
        self.assertEqual(targets("sed -i -f script.sed a"), ["/w/a"])
        self.assertEqual(targets("sed -i -- 's/a/b/' -a"), ["/w/-a"])
        self.assertIn("/w/a", targets("sed -i .bak 's/a/b/' a"))
        self.assertEqual(targets("sed 's/a/b/' a"), [])
        self.assertEqual(targets("sed -e 's/a/b/' a"), [])
        self.assertEqual(targets("sed -ei a"), [])
        self.assertEqual(targets("truncate -s 0 a"), ["/w/a"])
        self.assertEqual(targets("truncate -s0 a b"), ["/w/a", "/w/b"])
        self.assertEqual(targets("truncate -cs 0 a"), ["/w/a"])
        self.assertEqual(targets("truncate -s -10 a"), ["/w/a"])
        self.assertEqual(targets("truncate --size=0 a"), ["/w/a"])
        self.assertEqual(targets("truncate --size 0 a"), ["/w/a"])
        self.assertEqual(targets("truncate -r ref a"), ["/w/a"])
        self.assertEqual(targets("truncate --reference ref a"), ["/w/a"])
        self.assertEqual(targets("truncate -s 0 -- -a"), ["/w/-a"])

    def test_8_unresolvable_targets_are_skipped(self):
        cmd = "touch $a `b` c* d? [e] {f,g} ~/h ~ \"$i\" '$j' \"k*\" \\*l \"~m\" ''"
        self.assertEqual(targets(cmd), ["/w/$j", "/w/k*", "/w/*l", "/w/~m"])
        self.assertEqual(targets("echo > $f; echo > ~/g; echo > 'h*'"), ["/w/h*"])

    def test_9_unbalanced_quote_keeps_what_came_before(self):
        self.assertEqual(targets("touch a 'b"), ["/w/a"])
        self.assertEqual(targets('touch a; touch "b c'), ["/w/a"])

    def test_never_raises(self):
        for cmd in ("", ")", "(((", "$(", ">", ">&", "<<", "<<\n", "cat <<", "cd", "\\", "`", "'", '"', "a\\",
                    "<<<", "<&", "&>", "|&", ";;", "cd $( )", "> $(x)", "<<$(x)\nx"):
            shell.lex(cmd)
            shell.bash_targets(cmd, "/w")


class RecursiveRemovalTest(unittest.TestCase):
    """recursive_removals: the operands of rm with a recursive flag, in any cluster."""

    def removals(self, cmd):
        return [os.path.normpath(os.path.join(base, path)).replace("\\", "/") for path, base in shell.recursive_removals(cmd, "/w")]

    def test_flags(self):
        for flags in ("-r", "-R", "-rf", "-fr", "-Rf", "-vfr", "--recursive", "-f -r", "'-rf'"):
            self.assertEqual(self.removals("rm %s a b" % flags), ["/w/a", "/w/b"], flags)
        self.assertEqual(self.removals("cd s && /bin/rm -rf -- -x ."), ["/w/s/-x", "/w/s"])

    def test_not_recursive(self):
        for cmd in ("rm a", "rm -f a", "rm -- -r", "rm -i a", "touch -r a b", "cp -r a b", "rm --force a"):
            self.assertEqual(self.removals(cmd), [], cmd)


class Round5Test(unittest.TestCase):
    def test_deep_scopes_do_not_raise(self):
        self.assertEqual(targets("(" * 2000 + "touch a" + ")" * 2000), ["/w/a"])
        self.assertEqual(targets("echo " + "$(" * 2000 + "cd s; touch a" + ")" * 2000 + "; touch b"),
                         ["/w/s/a", "/w/b"])
        self.assertEqual(targets("(" * 2000 + "cd s; touch a"), ["/w/s/a"])

    def test_descriptors_are_ascii_digits_only(self):
        self.assertEqual(targets("touch ² <<EOF\nx\nEOF"), ["/w/²"])
        self.assertEqual(targets("cp a ²"), ["/w/²"])
        self.assertEqual(shell.lex("echo ²>f"), [("word", "echo"), ("word", "²"), ("op", ">"), ("word", "f")])
        self.assertEqual(targets("echo x >&²"), ["/w/²"])
        self.assertEqual(targets("pushd +²; touch a"), ["/w/+²/a"])


class CommandWordsTest(unittest.TestCase):
    def test_command_words_every_scope(self):
        commands = shell.command_words("a; (b x) | c && d $(e)")
        self.assertEqual(sorted(words[0] for words in commands), ["a", "b", "c", "d", "e"])
        self.assertIn(["b", "x"], commands)

    def test_command_words_drops_assignments_and_redirects(self):
        self.assertEqual(shell.command_words("A=1 B=2 git push -f > out.txt 2>&1 < in.txt"),
                         [["git", "push", "-f"]])
        self.assertEqual(shell.command_words("! time git push"), [["git", "push"]])

    def test_command_words_leaves_out_compound_syntax(self):
        cases = {
            "if git push -f; then echo a; fi": [["git", "push", "-f"], ["echo", "a"]],
            "for x in a b; do git push -f; done": [["git", "push", "-f"]],
            "while true; do (git commit -n); done": [["true"], ["git", "commit", "-n"]],
            "if a; then b; elif c; then d; else e; fi": [["a"], ["b"], ["c"], ["d"], ["e"]],
            "{ git push; }": [["git", "push"]],
            "for x\nin a b\ndo git push -f\ndone": [["git", "push", "-f"]],
            "for x\n\nin a b; do git push; done": [["git", "push"]],
            "select x\nin a b\ndo echo; done": [["echo"]],
            "case y\nin\nesac\ngit push": [["git", "push"]],
            "function f { git push; }": [["git", "push"]],
        }
        for cmd, expected in cases.items():
            with self.subTest(cmd=cmd):
                self.assertEqual(sorted(shell.command_words(cmd)), sorted(expected))

    def test_command_words_never_raises(self):
        self.assertEqual(shell.command_words("git push; echo \"open"), [["git", "push"], ["echo"]])
        for cmd in ("", ")", "(((", "$(", ">", "'"):
            shell.command_words(cmd)


class WindowsShellTest(unittest.TestCase):
    """PowerShell and cmd.exe write targets, recursive removals, and command_words."""

    def targets(self, cmd):
        return [os.path.normpath(os.path.join(base, path)).replace("\\", "/")
                for path, base in shell.bash_targets(cmd, "/w")]

    def removals(self, cmd):
        return [os.path.normpath(os.path.join(base, path)).replace("\\", "/")
                for path, base in shell.recursive_removals(cmd, "/w")]

    def test_powershell_writers(self):
        self.assertEqual(self.targets(r'Set-Content -Path footage\a.txt -Value "hi"'), ["/w/footage/a.txt"])
        self.assertEqual(self.targets(r'Set-Content footage\a.txt "hi"'), ["/w/footage/a.txt"])
        self.assertEqual(self.targets(r'Set-Content -Value "hi" -LiteralPath footage\a.txt'), ["/w/footage/a.txt"])
        self.assertEqual(self.targets(r'Set-Content -Path:footage\a.txt "hi"'), ["/w/footage/a.txt"])
        self.assertEqual(self.targets(r'sc footage\a.txt "hi"'), ["/w/footage/a.txt"])
        self.assertEqual(self.targets(r'Add-Content _archive\old.md "x"'), ["/w/_archive/old.md"])
        self.assertEqual(self.targets(r'Clear-Content stages\01_brief\output\done\brief.md'),
                         ["/w/stages/01_brief/output/done/brief.md"])
        self.assertEqual(self.targets(r'"pass" | Out-File stages\01_brief\output\teaser\check.md'),
                         ["/w/stages/01_brief/output/teaser/check.md"])
        self.assertEqual(self.targets(r'"pass" | Out-File -Encoding utf8 -FilePath footage\a.txt'),
                         ["/w/footage/a.txt"])
        self.assertEqual(self.targets(r'Remove-Item -Force footage\a.txt'), ["/w/footage/a.txt"])
        self.assertEqual(self.targets(r'Copy-Item a.txt footage\b.txt'), ["/w/footage/b.txt"])
        self.assertEqual(self.targets(r'Copy-Item -Path a.txt -Destination footage\b.txt'), ["/w/footage/b.txt"])
        self.assertEqual(self.targets(r'Copy-Item footage\a.txt _scratch\b.txt'), ["/w/_scratch/b.txt"])
        self.assertEqual(self.targets('Move-Item a.txt -Destination footage\\'), ["/w/footage"])
        self.assertEqual(self.targets('Move-Item footage\\a.txt _scratch\\'), ["/w/_scratch"])
        self.assertEqual(self.targets(r'New-Item -Path footage -Name a.txt -ItemType File'), ["/w/footage/a.txt"])
        self.assertEqual(self.targets(r'Set-Location footage; Set-Content a.txt "hi"'), ["/w/footage/a.txt"])
        self.assertEqual(self.targets(r'Push-Location footage; "x" | Out-File a.txt'), ["/w/footage/a.txt"])
        self.assertEqual(self.targets(r'Get-Content footage\a.txt'), [])

    def test_cmd_exe_writers(self):
        self.assertEqual(self.targets(r'del /f /q footage\a.txt'), ["/w/footage/a.txt"])
        self.assertEqual(self.targets(r'erase _archive\old.md'), ["/w/_archive/old.md"])
        self.assertEqual(self.targets(r'rd /s /q footage'), ["/w/footage"])
        self.assertEqual(self.targets(r'rmdir /s /q stages\01_brief'), ["/w/stages/01_brief"])
        self.assertEqual(self.targets(r'copy /y a.txt footage\b.txt'), ["/w/footage/b.txt"])
        self.assertEqual(self.targets(r'copy footage\a.txt _scratch\b.txt'), ["/w/_scratch/b.txt"])
        self.assertEqual(self.targets('move /y a.txt footage\\'), ["/w/footage"])
        self.assertEqual(self.targets(r'echo hi > footage\a.txt'), ["/w/footage/a.txt"])
        self.assertEqual(self.targets(r'echo hi >> _archive\old.md'), ["/w/_archive/old.md"])
        self.assertEqual(self.targets(r'cd /d footage && echo hi > a.txt'), ["/w/footage/a.txt"])
        self.assertEqual(self.targets(r'cd footage & del a.txt'), ["/w/footage/a.txt"])
        self.assertEqual(self.targets("cd C:\\outside && true &\nrm notes.md"), ["/w/notes.md"])

    def test_windows_recursive_removals(self):
        self.assertEqual(self.removals(r'Remove-Item -Recurse -Force footage'), ["/w/footage"])
        self.assertEqual(self.removals(r'ri -r stages\01_brief'), ["/w/stages/01_brief"])
        self.assertEqual(self.removals(r'rd /s /q footage'), ["/w/footage"])
        self.assertEqual(self.removals(r'rmdir /s /q stages\01_brief'), ["/w/stages/01_brief"])
        self.assertEqual(self.removals(r'del /s /q footage'), ["/w/footage"])
        self.assertEqual(self.removals(r'Remove-Item footage\a.txt'), [])
        self.assertEqual(self.removals(r'del /f /q footage\a.txt'), [])

    def test_windows_command_words_git_exe(self):
        self.assertIn(["git.exe", "push", "--force"], shell.command_words("git.exe push --force"))
        self.assertIn([r"C:\Program Files\Git\cmd\git.exe", "commit", "--no-verify", "-m", "x"],
                      shell.command_words(r'& "C:\Program Files\Git\cmd\git.exe" commit --no-verify -m "x"'))


if __name__ == "__main__":
    unittest.main()
