"""The design kit's four check scripts, each run as ws check runs it."""
import os
import shutil
import subprocess
import sys
import unittest

from helpers import LAYOUTS, PLUGIN, TmpCase, load_tool, make_tmp, png_bytes, run_ws

from werk import paths

KIT = os.path.join(PLUGIN, "kits", "design")
CHECKS = os.path.join(KIT, "checks")
RUN = "home page"
LOOK = ("# Look\n\n## Tokens\n\n| Token | Value | Use |\n| --- | --- | --- |\n"
        "| `--color-ink` | `#111111` | text |\n| `--color-accent` | `#0055FF` | links |\n"
        "| `--radius-card` | `8px` | cards |\n| `--space-2` | `8px` | gaps |\n"
        "| `--font-body` | `system-ui` | text |\n\n## Rules\nCalm.\n")
LOOK_FACT = "look.md: 5 tokens (2 colour, 1 radius)"
BRIEF = "# Home\n\n## States\n- default: the list\n- empty: no items yet\n- error: the load failed\n"
BRIEF_VERDICT = "brief: 3 states (default, empty, error)"


def git(args, cwd):
    subprocess.run(["git", "-c", "user.name=Werk Test", "-c", "user.email=test@example.com",
                    "-c", "commit.gpgsign=false"] + list(args), cwd=cwd, check=True, capture_output=True)


def workspace(layout="root"):
    """A workspace with _shared/look.md; nested is werk inside the git repository repo two, which
    holds one commit. Returns (workspace, session root)."""
    base = os.path.realpath(make_tmp())
    if layout == "root":
        root = ws = os.path.join(base, "ws one")
    else:
        root = os.path.join(base, "repo two")
        os.makedirs(root)
        git(["init", "-q"], root)
        put(root, "README.md", "# App\n")
        git(["add", "README.md"], root)
        git(["commit", "-q", "-m", "start"], root)
        ws = os.path.join(root, "werk")
    os.makedirs(os.path.join(ws, "_shared"))
    put(os.path.join(ws, "_shared"), "look.md", LOOK)
    return ws, root


def run_folder(ws, stage):
    folder = os.path.join(ws, "stages", stage, "output", RUN)
    os.makedirs(folder, exist_ok=True)
    return folder


def put(folder, name, text):
    path = os.path.join(folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if isinstance(text, bytes):
        with open(path, "wb") as handle:
            handle.write(text)
    else:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)


def run_check(stage, ws, folder, env=None):
    """(exit code, fact line, verdict line). Fails unless the script printed exactly a fact line and
    a verdict line on stdout and nothing on stderr. env, when given, is merged over os.environ."""
    result = subprocess.run([sys.executable, "-I", os.path.join(CHECKS, stage + ".py"), ws, folder],
                            cwd=ws, capture_output=True, text=True,
                            env=None if env is None else dict(os.environ, **env))
    lines = result.stdout.splitlines()
    if result.stderr or len(lines) != 2 or not all(line.strip() for line in lines):
        raise AssertionError("%s printed %r, stderr %r" % (stage, result.stdout, result.stderr))
    return result.returncode, lines[0], lines[1]


def head(git_root):
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=git_root, capture_output=True, text=True,
                          check=True).stdout.strip()


def shots(folder, names, widths=(390, 1280), pasted=False):
    for name in names:
        for width in widths:
            if pasted:
                put(folder, "%s-%d-pasted.png" % (name, width), png_bytes(width * 2, 10))
            else:
                put(folder, "%s-%d.png" % (name, width), png_bytes(width, 10))


class BriefCheckTest(TmpCase):
    def check(self, look=LOOK, brief=BRIEF):
        ws, _ = workspace()
        if look is None:
            os.remove(os.path.join(ws, "_shared", "look.md"))
        else:
            put(os.path.join(ws, "_shared"), "look.md", look)
        folder = run_folder(ws, "01_brief")
        if brief is not None:
            put(folder, "brief.md", brief)
        return run_check("01_brief", ws, folder)

    def tokens(self, *rows):
        return "## Tokens\n\n| Token | Value | Use |\n| --- | --- | --- |\n" + "".join(
            "| `%s` | `%s` | x |\n" % row for row in rows)

    def last(self, **kwargs):
        code, _, line = self.check(**kwargs)
        return code, line

    def test_pass(self):
        self.assertEqual(self.check(), (0, LOOK_FACT, BRIEF_VERDICT))

    def test_look_missing(self):
        self.assertEqual(self.last(look=None), (1, "look.md is missing"))

    def test_no_tokens_section(self):
        self.assertEqual(self.last(look="# Look\n"), (1, "look.md has no ## Tokens section"))

    def test_no_rows(self):
        with open(os.path.join(KIT, "shared", "look.md"), encoding="utf-8") as handle:
            shipped = handle.read()
        self.assertEqual(self.last(look=shipped), (1, "look.md: the token table has no rows"))

    def test_bad_row(self):
        look = self.tokens(("--color-ink", "#111"), ("--radius-card", "4px")) + "| --color-bad | #fff | x |\n"
        self.assertEqual(self.last(look=look), (1, "look.md: row 3 is not written as | `--name` | `value` | use |"))

    def test_token_twice(self):
        look = self.tokens(("--color-ink", "#111"), ("--radius-card", "4px"), ("--color-ink", "#222"))
        self.assertEqual(self.last(look=look), (1, "look.md: --color-ink appears twice"))

    def test_no_colour_token(self):
        self.assertEqual(self.last(look=self.tokens(("--radius-card", "4px"))),
                         (1, "look.md: the token table has no --color- token"))

    def test_no_radius_token(self):
        self.assertEqual(self.last(look=self.tokens(("--color-ink", "#111"))),
                         (1, "look.md: the token table has no --radius- token"))

    def test_not_a_colour(self):
        look = self.tokens(("--color-ink", "black"), ("--radius-card", "4px"))
        self.assertEqual(self.last(look=look), (1, "look.md: --color-ink is not a colour value"))

    def test_not_a_length(self):
        look = self.tokens(("--color-ink", "#111"), ("--radius-card", "big"))
        self.assertEqual(self.last(look=look), (1, "look.md: --radius-card is not a length"))

    def test_colour_token_holding_var_is_not_a_colour(self):
        look = self.tokens(("--color-ink", "hsl(var(--primary))"), ("--radius-card", "4px"))
        self.assertEqual(self.last(look=look), (1, "look.md: --color-ink is not a colour value"))

    def test_radius_token_may_be_a_percentage(self):
        look = self.tokens(("--color-ink", "#111"), ("--radius-round", "50%"))
        self.assertEqual(self.check(look=look), (0, "look.md: 2 tokens (1 colour, 1 radius)", BRIEF_VERDICT))

    def test_brief_missing(self):
        self.assertEqual(self.last(brief=None), (1, "brief.md is missing"))

    def test_no_states_section(self):
        self.assertEqual(self.last(brief="# Home\n- default: x\n"), (1, "brief.md has no ## States section"))

    def test_no_states(self):
        self.assertEqual(self.last(brief="## States\n\nNone yet.\n"), (1, "brief.md lists no states"))

    def test_bad_state(self):
        self.assertEqual(self.last(brief="## States\n- default: x\n- Empty state\n"),
                         (1, "brief.md: a state is not written as - <state>: <text>"))

    def test_state_twice(self):
        self.assertEqual(self.last(brief="## States\n- empty: x\n- empty: y\n"),
                         (1, "brief.md: state empty appears twice"))


class DraftsCheckTest(TmpCase):
    def folder(self, drafts=("a", "b", "c")):
        ws, _ = workspace()
        folder = run_folder(ws, "02_drafts")
        for name in drafts:
            put(folder, name + ".html", "<p>%s</p>\n" % name)
        return ws, folder

    def last(self, ws, folder):
        code, _, line = run_check("02_drafts", ws, folder)
        return code, line

    def test_pass(self):
        ws, folder = self.folder()
        shots(folder, "abc")
        self.assertEqual(self.last(ws, folder), (0, "drafts: 3 drafts at 390 and 1280"))

    def test_partial(self):
        ws, folder = self.folder()
        shots(folder, "ab")
        shots(folder, "c", pasted=True)
        self.assertEqual(self.last(ws, folder),
                         (3, "drafts: 3 drafts at 390 and 1280; 2 screenshots pasted, sizes not checked"))

    def test_no_drafts(self):
        ws, folder = self.folder(())
        self.assertEqual(self.last(ws, folder), (1, "no drafts: write each draft as <name>.html"))

    def test_only_one(self):
        ws, folder = self.folder(("a",))
        shots(folder, "a")
        self.assertEqual(self.last(ws, folder), (1, "only one draft: the pick needs at least two"))

    def test_bad_name(self):
        ws, folder = self.folder(("a", "Big One"))
        self.assertEqual(self.last(ws, folder), (1, "draft Big One.html: the name is not a lower-case slug"))

    def test_missing_screenshot(self):
        ws, folder = self.folder()
        shots(folder, "abc", widths=(1280,))
        self.assertEqual(self.last(ws, folder), (1, "a.html has no screenshot at 390"))

    def test_wrong_width(self):
        ws, folder = self.folder()
        shots(folder, "abc")
        put(folder, "b-1280.png", png_bytes(1024, 10))
        self.assertEqual(self.last(ws, folder), (1, "b-1280.png is 1024 pixels wide, not 1280"))

    def test_not_png(self):
        ws, folder = self.folder()
        shots(folder, "abc")
        put(folder, "b-1280.png", "not a picture\n")
        self.assertEqual(self.last(ws, folder), (1, "b-1280.png is not a PNG file"))

    def test_orphan(self):
        ws, folder = self.folder(("a", "b"))
        shots(folder, "abc")
        self.assertEqual(self.last(ws, folder), (1, "c-390.png belongs to no draft"))

    def test_drafts_pasted_table(self):
        pasted_table(self, lambda: self.folder(("a", "b")), self.last, "drafts: 2 drafts at 390 and 1280")

    def test_folders_are_not_drafts_or_screenshots(self):
        ws, folder = self.folder(("a", "b"))
        shots(folder, "ab")
        os.mkdir(os.path.join(folder, "c.html"))
        self.assertEqual(self.last(ws, folder), (0, "drafts: 2 drafts at 390 and 1280"))
        os.remove(os.path.join(folder, "a-390.png"))
        os.mkdir(os.path.join(folder, "a-390-pasted.jpg"))
        self.assertEqual(self.last(ws, folder), (1, "a.html has no screenshot at 390"))
        os.rmdir(os.path.join(folder, "a-390-pasted.jpg"))
        os.mkdir(os.path.join(folder, "a-390.png"))
        self.assertEqual(self.last(ws, folder), (1, "a.html has no screenshot at 390"))


def pasted_table(case, made, last, both):
    """Review Focus 3 for a run folder judged for names a and b at 390 and 1280. made is a function
    giving a fresh (workspace, run folder); last runs the check; both is the pass verdict."""
    cases = (
        ("mixed", {"a-390.png": 390, "a-1280-pasted.png": 2560, "b-390-pasted.png": 780, "b-1280.png": 1280},
         (3, both + "; 2 screenshots pasted, sizes not checked")),
        ("pasted jpg", {"a-390.png": 390, "a-1280.png": 1280, "b-390-pasted.jpg": JPEG, "b-1280.png": 1280},
         (3, both + "; 1 screenshots pasted, sizes not checked")),
        ("shot wins", {"a-390.png": 390, "a-390-pasted.png": 780, "a-1280.png": 1280, "b-390.png": 390,
                       "b-1280.png": 1280, "b-1280-pasted.jpeg": "jpeg"}, (0, both)),
        ("only pasted", {"a-390-pasted.png": 1, "a-1280-pasted.png": PNG_SIGNATURE, "b-390-pasted.jpg": JPEG,
                         "b-1280-pasted.jpeg": JPEG}, (3, both + "; 4 screenshots pasted, sizes not checked")),
        ("pasted not png", {"a-390.png": 390, "a-1280.png": 1280, "b-390-pasted.png": "text",
                            "b-1280.png": 1280}, (1, "b-390-pasted.png is not a PNG picture")),
        ("pasted jpg is text", {"a-390.png": 390, "a-1280.png": 1280, "b-390-pasted.jpg": "x",
                                "b-1280.png": 1280}, (1, "b-390-pasted.jpg is not a JPEG picture")),
        ("pasted jpeg is a png", {"a-390.png": 390, "a-1280.png": 1280, "b-390.png": 390,
                                  "b-1280-pasted.jpeg": png_bytes(10, 10)}, (1, "b-1280-pasted.jpeg is not a JPEG picture")),
        ("pasted png is a jpeg", {"a-390.png": 390, "a-1280-pasted.png": JPEG, "b-390.png": 390,
                                  "b-1280.png": 1280}, (1, "a-1280-pasted.png is not a PNG picture")),
    )
    for name, files, expected in cases:
        with case.subTest(case=name):
            ws, folder = made()
            for file, content in files.items():
                put(folder, file, png_bytes(content, 10) if isinstance(content, int) else content)
            case.assertEqual(last(ws, folder), expected)


JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


SCREEN_CSS = ".card {\n  color: var(--color-ink);\n  border-radius: var(--radius-card);\n}\n"


class BuildCheckTest(TmpCase):
    def setup(self, files=None, build="# Build\n\nScreen in the run folder.\n", layout="root"):
        ws, root = workspace(layout)
        folder = run_folder(ws, "04_build")
        if build is not None:
            put(folder, "build.md", build)
        for name, text in (files if files is not None else {"screen.css": SCREEN_CSS}).items():
            put(folder, name, text)
        return ws, root, folder

    def check(self, **kwargs):
        ws, _, folder = self.setup(**kwargs)
        return run_check("04_build", ws, folder)

    def last(self, **kwargs):
        code, _, line = self.check(**kwargs)
        return code, line

    def test_pass(self):
        files = {"screen.css": SCREEN_CSS, "screen.html": "<a href=\"#add\">Add</a>\n", "tokens.css":
                 ":root {\n  --color-ink: #111;\n}\n"}
        self.assertEqual(self.check(files=files),
                         (0, "build: 3 files scanned, 0 literals",
                          "build: 3 files scanned, no literal colour or radius outside the tokens"))

    def test_no_usable_table(self):
        for look in ("# Look\n", LOOK.replace("| `--space-2` | `8px` |", "| --space-2 | 8px |")):
            with self.subTest(look=look[:20]):
                ws, _, folder = self.setup()
                put(os.path.join(ws, "_shared"), "look.md", look)
                self.assertEqual(run_check("04_build", ws, folder)[::2],
                                 (1, "look.md has no usable token table: run ws check 01_brief first"))

    def test_build_md_missing(self):
        self.assertEqual(self.last(build=None), (1, "build.md is missing"))

    def test_outside_the_project(self):
        self.assertEqual(self.last(build="## Files\n- `../outside.css`\n"),
                         (1, "build.md: ../outside.css is outside the project"))

    def test_listed_file_missing(self):
        self.assertEqual(self.last(build="## Files\n- `src/app.css`\n"),
                         (1, "build.md: src/app.css does not exist"))

    def test_nothing_to_scan(self):
        self.assertEqual(self.last(files={"notes.txt": "#fff\n"}),
                         (1, "nothing to scan: no front-end file in the run folder or in build.md"))

    def test_colour_not_a_token(self):
        css = ".a {\n  margin: 0;\n}\n.b { color: #ff0000; }\n"
        self.assertEqual(self.last(files={"screen.css": css}), (1, "screen.css:4: the colour #ff0000 is not a token"))

    def test_colour_equal_to_a_token_names_it(self):
        self.assertEqual(self.last(files={"screen.css": "a { color: #05f; }\n"}),
                         (1, "screen.css:1: the colour #05f is not a token; use var(--color-accent)"))

    def test_radius_not_a_token(self):
        css = "\n" * 8 + ".card { border-radius: 6px; }\n"
        self.assertEqual(self.last(files={"screen.css": css}), (1, "screen.css:9: the radius 6px is not a token"))

    def test_custom_property_not_a_token(self):
        self.assertEqual(self.last(files={"tokens.css": ":root {\n\n  --brand: #f00;\n}\n"}),
                         (1, "tokens.css:3: --brand holds a literal but is not in look.md"))

    def test_token_with_another_value(self):
        self.assertEqual(self.last(files={"tokens.css": ":root {\n\n  --color-ink: #ff0000;\n}\n"}),
                         (1, "tokens.css:3: --color-ink is #ff0000 here, #111111 in look.md"))

    def test_first_literal_by_path_then_line(self):
        files = {"b.css": "a { color: #123456; }\n", "a.css": "\n\nb { border-radius: 2px; }\n",
                 "c.html": "<p>ok</p>\n", "d.js": "x = 1;\n"}
        self.assertEqual(self.check(files=files),
                         (1, "build: 4 files scanned, 2 literals", "a.css:3: the radius 2px is not a token"))

    def test_build_fact_line_singular(self):
        self.assertEqual(self.check(files={"screen.css": "a { border-radius: 4px; }\n"})[:2],
                         (1, "build: 1 files scanned, 1 literal"))
        self.assertEqual(self.check(files={"screen.css": "a { border-radius: 4px 8px; }\n"})[:2],
                         (1, "build: 1 files scanned, 2 literals"))

    def test_build_literal_table(self):
        fail = ("color: #FF0000;", '<div class="bg-[#fff]">', "const c = '#1a2b3c';", "color: rgb(0 0 0 / 50%);",
                "border-radius: 6px;", "style={{ borderRadius: '0.5rem' }}", "border-top-left-radius: 4px;",
                "--brand: #f00;", "/* #fff */", "border-radius: 50%;", "--color-ink: #ff0000;")
        ok = ("--color-ink: #111111;", "color: var(--color-ink);", "border-radius: 0;",
              "border-radius: var(--radius-card);", '<a href="#add">', "&#123;", "width: calc(var(--radius-card) * 2);",
              "color: red;", "#add-item {", "this.#add = 1;", '<a href="/page#cafe">', "// see #1234",
              "color: hsl(var(--primary));", "color: rgb(var(--color-ink) / 50%);")
        for line, code in [(line, 1) for line in fail] + [(line, 0) for line in ok]:
            with self.subTest(line=line):
                self.assertEqual(self.check(files={"screen.css": line + "\n"})[0], code)

    def test_declarations_span_lines(self):
        self.assertEqual(self.last(files={"screen.css": "a {\n  border-radius:\n    6px;\n}\n"}),
                         (1, "screen.css:3: the radius 6px is not a token"))
        self.assertEqual(self.check(files={"screen.css": "a {\n  color: rgb(\n    var(--x) / 50%);\n}\n"})[0], 0)
        self.assertEqual(self.check(files={"screen.css": "a { border-radius: 4px 8px; }\n"})[:2],
                         (1, "build: 1 files scanned, 2 literals"))

    def test_declaration_rule(self):
        cases = (
            ("a {\n  border-radius: var(--radius-card)\n  width: 10px\n}\n", (0, None)),
            ("a\n  border-radius: var(--radius-card)\n  width: 10px\n", (0, None)),
            ("a {\n  border-radius:\n    6px;\n}\n", (1, "screen.css:3: the radius 6px is not a token")),
            ("a {\n  border-radius: calc(\n    6px);\n}\n", (1, "screen.css:3: the radius 6px is not a token")),
            ("a { border-radius: var(--radius-card, 6px); }\n", (1, "screen.css:1: the radius 6px is not a token")),
            ("a { border-radius: calc(var(--radius-card) * 2); }\n", (0, None)),
        )
        for css, (code, line) in cases:
            with self.subTest(css=css):
                result = self.check(files={"screen.css": css})
                self.assertEqual(result[0], code)
                if line:
                    self.assertEqual(result[2], line)

    def test_custom_property_literal_keeps_its_line(self):
        self.assertEqual(self.last(files={"tokens.css": ":root {\n  --brand:\n    #f00;\n}\n"}),
                         (1, "tokens.css:3: --brand holds a literal but is not in look.md"))
        build = load_tool(os.path.join(CHECKS, "04_build.py"))
        self.assertEqual(build.literals(":root {\n  --color-ink:\n    rgb(1 2 3);\n}\n", {"--color-ink": "#111"}),
                         [(3, "token", "--color-ink", "rgb(1 2 3) here, #111 in look.md")])

    def test_custom_property_reports_every_literal_line(self):
        build = load_tool(os.path.join(CHECKS, "04_build.py"))
        self.assertEqual(build.literals(":root {\n  --brand: linear-gradient(\n    #fff,\n    #f00);\n}\n", {}),
                         [(3, "custom", "--brand", ""), (4, "custom", "--brand", "")])

    def test_custom_property_scan_resumes_after_the_declaration(self):
        build = load_tool(os.path.join(CHECKS, "04_build.py"))
        self.assertEqual(build.literals(':root {\n  --example: "Use --brand: #f00";\n}\n', {}),
                         [(2, "custom", "--example", "")])

    def test_custom_property_counts_every_literal(self):
        build = load_tool(os.path.join(CHECKS, "04_build.py"))
        css = ":root {\n  --brand: linear-gradient(#fff, #000,\n    #f00);\n}\n"
        self.assertEqual(build.literals(css, {}),
                         [(2, "custom", "--brand", ""), (2, "custom", "--brand", ""), (3, "custom", "--brand", "")])
        self.assertEqual(self.check(files={"tokens.css": css})[:2], (1, "build: 1 files scanned, 3 literals"))

    def test_quoted_strings_are_opaque_for_structure(self):
        build = load_tool(os.path.join(CHECKS, "04_build.py"))
        for css in (':root {\n  --example: "Use; --brand: #f00";\n}\n',
                    ":root {\n  --example: 'it\\'s; --brand: #f00';\n}\n",
                    ':root {\n  --example: "a \\"quote\\"} --brand: #f00";\n}\n'):
            with self.subTest(css=css):
                self.assertEqual(build.literals(css, {}), [(2, "custom", "--example", "")])
        self.assertEqual(build.literals("a { border-radius: var(--radius-card, \")\") 6px; }\n", {}),
                         [(1, "radius", "6px", "")])
        self.assertEqual(build.literals("a { color: rgb(var(--x) \")\" / 50%); }\n", {}), [])

    def test_quoted_parenthesis_does_not_hide_the_next_declaration(self):
        for quoted in ('"("', "'('", '")"', '"\\("'):
            with self.subTest(quoted=quoted):
                css = ":root {\n  --example: %s;\n  --radius-card: 6px;\n}\n" % quoted
                self.assertEqual(self.last(files={"tokens.css": css}),
                                 (1, "tokens.css:3: --radius-card is 6px here, 8px in look.md"))

    def test_value_walker_table(self):
        build = load_tool(os.path.join(CHECKS, "04_build.py"))
        radius = (1, "token", "--radius-card", "6px here, 8px in look.md")
        cases = (
            (':root {\n  --example: "a\\\n; --brand: #f00";\n}\n', [(3, "custom", "--example", "")]),
            (":root { --example: /* it's fine */ 0; --radius-card: 6px; }\n", [radius]),
            (':root { --example: foo\\"bar; --radius-card: 6px; }\n', [radius]),
            (':root {\n  --example: "(";\n  --radius-card: 6px;\n}\n',
             [(3, "token", "--radius-card", "6px here, 8px in look.md")]),
            (':root {\n  --example: "Use; --brand: #f00";\n}\n', [(2, "custom", "--example", "")]),
            ('a { content: ")"; border-radius: 6px; }\n', [(1, "radius", "6px", "")]),
            (":root {\n  --radius-card: 6px;\n  /* it's */\n  --brand: #f00;\n}\n",
             [(2, "token", "--radius-card", "6px here, 8px in look.md"), (4, "custom", "--brand", "")]),
            ('<div style="border-radius: 0; width: 10px">x</div>\n', []),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(build.literals(text, {"--radius-card": "8px"}), expected)

    def test_custom_property_compares_normalised(self):
        ws, _, folder = self.setup(files={"tokens.css": ":root {\n  --color-shade: rgb(0 0 0);\n}\n"})
        put(os.path.join(ws, "_shared"), "look.md",
            LOOK.replace("| `--font-body`", "| `--color-shade` | `rgb(0  0  0)` | x |\n| `--font-body`"))
        self.assertEqual(run_check("04_build", ws, folder)[0], 0)

    @unittest.skipIf(os.name == "nt", "NTFS forbids * in filenames")
    def test_git_reads_paths_literally(self):
        listed = "## Base\n`BASE`\n\n## Files\n- `src/*.css`\n"
        ws, _, folder = self.nested(listed, {"src/*.css": "a { color: #123456; }\n"})
        self.assertEqual(run_check("04_build", ws, folder)[::2],
                         (1, "src/*.css:1: the colour #123456 is not a token"))

    def test_base_that_looks_like_hex_but_is_a_name(self):
        ws, root, folder = self.nested("## Base\n`deadbee`\n\n## Files\n- `src/app.css`\n", {})
        git(["tag", "deadbee"], root)
        self.assertEqual(run_check("04_build", ws, folder)[::2], (1, "build.md: ## Base deadbee is not a commit"))
        ws, root, folder = self.nested("## Base\n`BASE`\n\n## Files\n- `src/app.css`\n", {})
        with open(os.path.join(folder, "build.md"), encoding="utf-8") as handle:
            text = handle.read()
        put(folder, "build.md", text.replace(head(root), head(root).upper()))
        self.assertEqual(run_check("04_build", ws, folder)[0], 0)

    def test_build_scans_despite_missing_radius_token(self):
        ws, _, folder = self.setup(files={"screen.css": "a { border-radius: 6px; }\n"})
        put(os.path.join(ws, "_shared"), "look.md", LOOK.replace("| `--radius-card` | `8px` | cards |\n", ""))
        self.assertEqual(run_check("04_build", ws, folder)[::2], (1, "screen.css:1: the radius 6px is not a token"))

    def nested(self, files_md, edits, untracked=()):
        """A nested workspace whose repository holds src/app.css with a legacy literal at its base."""
        ws, root, folder = self.setup(files={}, build=None, layout="nested")
        put(root, "src/app.css", "body { color: #abcdef; }\n")
        git(["add", "src"], root)
        git(["commit", "-q", "-m", "app"], root)
        put(folder, "build.md", files_md.replace("BASE", head(root)))
        for name, text in edits.items():
            put(root, name, text)
        return ws, root, folder

    def test_build_files_resolve_from_session_root(self):
        listed = "## Base\n`BASE`\n\n## Files\n- `src/app.css`\n- `src/new.css` (new)\n"
        legacy = "body { color: #abcdef; }\n.card { color: var(--color-ink); }\n"
        ws, _, folder = self.nested(listed, {"src/app.css": legacy, "src/new.css": "a { margin: 0; }\n"})
        self.assertEqual(run_check("04_build", ws, folder),
                         (0, "build: 2 files scanned, 0 literals",
                          "build: 2 files scanned, no literal colour or radius outside the tokens"))
        ws, _, folder = self.nested(listed, {"src/app.css": legacy + "a { border-radius: 6px; }\n",
                                             "src/new.css": "\nb { color: #123456; }\n"})
        self.assertEqual(run_check("04_build", ws, folder)[1:],
                         ("build: 2 files scanned, 2 literals", "src/app.css:3: the radius 6px is not a token"))
        ws, _, folder = self.nested(listed, {"src/app.css": legacy, "src/new.css": "a {}\n", "src/x.css": "a {}\n"})
        self.assertEqual(run_check("04_build", ws, folder)[::2], (1, "src/x.css changed but is not listed in build.md"))

    def test_build_refuses_path_outside_session_root(self):
        base = "## Base\n`BASE`\n\n## Files\n"
        paths_to_test = ("../outside.css", "/etc/hosts") if os.name == "nt" else ("../outside.css", "/etc/hosts", "src/link.css")
        for path in paths_to_test:
            with self.subTest(path=path):
                ws, root, folder = self.nested(base + "- `%s`\n" % path, {})
                put(os.path.dirname(root), "outside.css", "a { color: #fff; }\n")
                if path == "src/link.css":
                    os.symlink(os.path.join(os.path.dirname(root), "outside.css"), os.path.join(root, "src", "link.css"))
                self.assertEqual(run_check("04_build", ws, folder)[::2],
                                 (1, "build.md: %s is outside the project" % path))

    def test_git_failure_fails_naming_the_file(self):
        listed = "## Base\n`BASE`\n\n## Files\n- `src/app.css`\n"
        ws, _, folder = self.nested(listed, {"src/app.css": "body { color: #abcdef; }\na { color: #fff; }\n"})
        bin_folder = make_tmp()
        real_git = shutil.which("git")
        if os.name == "nt":
            py = os.path.join(bin_folder, "fake_git.py")
            with open(py, "w", encoding="utf-8") as handle:
                handle.write("import subprocess, sys\n"
                             "args = [a.replace('{commit}', '^{commit}') if '{commit}' in a and '^{commit}' not in a else a for a in sys.argv[1:]]\n"
                             "if '-U0' in args: sys.exit(128)\n"
                             "sys.exit(subprocess.call([%r] + args))\n" % real_git)
            with open(os.path.join(bin_folder, "git.cmd"), "w", encoding="utf-8", newline="\r\n") as handle:
                handle.write('@echo off\n"%s" -I "%s" %%*\n' % (sys.executable, py))
        else:
            wrapper = os.path.join(bin_folder, "git")
            with open(wrapper, "w", encoding="utf-8") as handle:
                handle.write('#!/bin/sh\ncase "$*" in *-U0*) exit 128;; esac\nexec %s "$@"\n' % real_git)
            os.chmod(wrapper, 0o755)
        env = {"PATH": bin_folder + os.pathsep + os.environ.get("PATH", "")}
        self.assertEqual(run_check("04_build", ws, folder, env)[::2],
                         (1, "src/app.css: git diff failed, so its changed lines are unknown"))

    def test_base_must_be_a_commit_id(self):
        for name in ("HEAD", "keep", "v1"):
            with self.subTest(base=name):
                ws, root, folder = self.nested("## Base\n`%s`\n\n## Files\n- `src/app.css`\n" % name, {})
                git(["branch", "keep"], root)
                git(["tag", "v1"], root)
                self.assertEqual(run_check("04_build", ws, folder)[::2],
                                 (1, "build.md: ## Base %s is not a commit" % name))

    def test_ignored_listed_file_is_scanned_whole(self):
        listed = "## Base\n`BASE`\n\n## Files\n- `src/ignored.css`\n"
        ws, root, folder = self.nested(listed, {".gitignore": "src/ignored.css\n",
                                                "src/ignored.css": "a { color: #123456; }\n"})
        self.assertEqual(run_check("04_build", ws, folder)[::2],
                         (1, "src/ignored.css:1: the colour #123456 is not a token"))

    def test_no_base(self):
        ws, _, folder = self.nested("## Files\n- `src/app.css`\n", {})
        self.assertEqual(run_check("04_build", ws, folder)[::2],
                         (1, "build.md has no ## Base: write the commit git rev-parse HEAD gave before the first edit"))

    def test_base_not_a_commit(self):
        ws, _, folder = self.nested("## Base\n`1234abc`\n\n## Files\n- `src/app.css`\n", {})
        self.assertEqual(run_check("04_build", ws, folder)[::2], (1, "build.md: ## Base 1234abc is not a commit"))

    def test_empty_files_list_in_nested_layout(self):
        ws, _, folder = self.nested("## Base\n`BASE`\n\n## Files\n", {"src/x.css": "a {}\n"})
        self.assertEqual(run_check("04_build", ws, folder)[::2], (1, "src/x.css changed but is not listed in build.md"))
        ws, _, folder = self.nested("## Base\n`BASE`\n\n## Files\n", {"src/app.css": "a { margin: 0; }\n"})
        self.assertEqual(run_check("04_build", ws, folder)[::2], (1, "src/app.css changed but is not listed in build.md"))
        ws, _, folder = self.nested("## Files\n", {})
        put(folder, "screen.css", SCREEN_CSS)
        self.assertEqual(run_check("04_build", ws, folder)[::2],
                         (1, "build.md has no ## Base: write the commit git rev-parse HEAD gave before the first edit"))
        self.assertEqual(self.check(build="# Build\n\n## Files\n"),
                         (0, "build: 1 files scanned, 0 literals",
                          "build: 1 files scanned, no literal colour or radius outside the tokens"))

    def test_literal_spanning_lines_kept_when_any_line_is_added(self):
        ws, root, folder = self.nested("## Base\n`BASE`\n\n## Files\n- `src/app.css`\n", {})
        put(root, "src/app.css", "a {\n  color: rgb(\n    var(--x)\n  );\n}\n")
        git(["add", "src"], root)
        git(["commit", "-q", "-m", "rgb"], root)
        put(folder, "build.md", "## Base\n`%s`\n\n## Files\n- `src/app.css`\n" % head(root))
        self.assertEqual(run_check("04_build", ws, folder)[0], 0)
        put(root, "src/app.css", "a {\n  color: rgb(\n    12 34 56\n  );\n}\n")
        self.assertEqual(run_check("04_build", ws, folder)[::2],
                         (1, "src/app.css:2: the colour rgb( 12 34 56 ) is not a token"))

    def test_url_payload_opens_no_comment(self):
        cases = (
            ("background: url(https://example.invalid/a); color: #1234;\n",
             "screen.css:1: the colour #1234 is not a token"),
            ("background: url(/assets/*); color: #1234;\n", "screen.css:1: the colour #1234 is not a token"),
            ("background: url('/assets/*'); color: #1234;\n", "screen.css:1: the colour #1234 is not a token"),
            ('background: URL( "//cdn.invalid/a" ); color: #1234;\n', "screen.css:1: the colour #1234 is not a token"),
        )
        for css, line in cases:
            with self.subTest(css=css):
                self.assertEqual(self.last(files={"screen.css": css}), (1, line))
        self.assertEqual(self.check(files={"screen.css": "/* see #1234 */\n"})[0], 0)
        self.assertEqual(self.check(files={"screen.css": "a { color: red; } // see #1234\n"})[0], 0)
        build = load_tool(os.path.join(CHECKS, "04_build.py"))
        self.assertEqual(build.literals("a { --x: url(/a/*); --brand: #f00; }\n", {}),
                         [(1, "custom", "--brand", "")])

    def test_manifests_equal_werk(self):
        self.assertEqual(load_tool(os.path.join(CHECKS, "04_build.py")).MANIFESTS, paths.MANIFESTS)

    def test_token_readers_agree(self):
        brief = load_tool(os.path.join(CHECKS, "01_brief.py"))
        build = load_tool(os.path.join(CHECKS, "04_build.py"))
        texts = (LOOK, "", "# Look\n", "## Tokens\n\n| Token | Value | Use |\n| --- | --- | --- |\n",
                 LOOK.replace("#0055FF", "blue"), LOOK.replace("#0055FF", "hsl(var(--primary))"),
                 LOOK + "| `--color-ink` | `#222` | x |\n",
                 LOOK.replace("| `--space-2`", "| --space-2"))
        for text in texts:
            with self.subTest(text=text[:30]):
                self.assertEqual(build.read_tokens(text), brief.read_tokens(text))


class ReviewCheckTest(TmpCase):
    def folder(self, brief=BRIEF):
        ws, _ = workspace()
        if brief is not None:
            put(run_folder(ws, "01_brief"), "brief.md", brief)
        return ws, run_folder(ws, "05_review")

    def last(self, ws, folder):
        code, _, line = run_check("05_review", ws, folder)
        return code, line

    def test_pass(self):
        ws, folder = self.folder()
        shots(folder, ("default", "empty", "error"))
        self.assertEqual(self.last(ws, folder), (0, "review: 3 states at 390 and 1280"))

    def test_partial(self):
        ws, folder = self.folder()
        shots(folder, ("default", "empty"))
        shots(folder, ("error",), pasted=True)
        self.assertEqual(self.last(ws, folder),
                         (3, "review: 3 states at 390 and 1280; 2 screenshots pasted, sizes not checked"))

    def test_brief_missing(self):
        ws, folder = self.folder(None)
        self.assertEqual(self.last(ws, folder), (1, "the brief of %s is missing" % RUN))

    def test_no_states(self):
        ws, folder = self.folder("## States\n")
        self.assertEqual(self.last(ws, folder), (1, "the brief of %s lists no states" % RUN))

    def test_missing_state(self):
        ws, folder = self.folder()
        shots(folder, ("default", "empty"))
        shots(folder, ("error",), widths=(1280,))
        self.assertEqual(self.last(ws, folder), (1, "state error has no screenshot at 390"))

    def test_wrong_width(self):
        ws, folder = self.folder()
        shots(folder, ("default", "empty", "error"))
        put(folder, "error-1280.png", png_bytes(1200, 10))
        self.assertEqual(self.last(ws, folder), (1, "error-1280.png is 1200 pixels wide, not 1280"))

    def test_pasted_table(self):
        pasted_table(self, lambda: self.folder("## States\n- a: x\n- b: y\n"), self.last,
                     "review: 2 states at 390 and 1280")

    def test_folders_are_not_screenshots(self):
        ws, folder = self.folder()
        shots(folder, ("default", "empty"))
        shots(folder, ("error",), widths=(1280,))
        os.mkdir(os.path.join(folder, "error-390-pasted.jpg"))
        self.assertEqual(self.last(ws, folder), (1, "state error has no screenshot at 390"))

    def test_unknown_state(self):
        ws, folder = self.folder()
        shots(folder, ("default", "empty", "error", "loading"))
        self.assertEqual(self.last(ws, folder), (1, "loading-390.png names no state of the brief"))


class ThroughWsCheckTest(TmpCase):
    def test_partial_writes_pass_with_partial_line(self):
        plan = os.path.join(KIT, "plan.json")
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                base = os.path.realpath(make_tmp())
                if layout == "root":
                    root = os.path.join(base, "ws one")
                    os.makedirs(root)
                else:
                    root = os.path.join(base, "repo two")
                    os.makedirs(root)
                    git(["init", "-q"], root)
                ws = root if layout == "root" else os.path.join(root, "werk")
                result = run_ws(["new", plan, "--dir", root], cwd=base)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                result = run_ws(["make", "run", "home-page"], cwd=ws)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                folder = os.path.join(ws, "stages", "02_drafts", "output", "home-page")
                for name in "ab":
                    put(folder, name + ".html", "<p>%s</p>\n" % name)
                shots(folder, "ab", pasted=True)
                result = run_ws(["check", "02_drafts", "home-page"], cwd=ws)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                with open(os.path.join(folder, "check.md"), encoding="utf-8") as handle:
                    lines = handle.read().splitlines()
                self.assertEqual(lines[0], "pass")
                self.assertIn("| partial: drafts: 2 drafts at 390 and 1280; 4 screenshots pasted, sizes not checked",
                              lines[1])


if __name__ == "__main__":
    unittest.main()
