import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

from helpers import ROOT

SITE = os.path.join(ROOT, "site")
DOCS = os.path.join(ROOT, "docs")
CHECK_LINKS = os.path.join(SITE, "check_links.py")
CI = os.path.join(ROOT, ".github", "workflows", "ci.yml")
EXACT = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
DEPENDENCIES = ["@astrojs/markdown-remark", "@astrojs/starlight", "astro"]
# Git-ignored folders an npm install or a build would make; none holds a page of the site.
BUILT = {"node_modules", "dist", ".astro"}
# The git-ignored copy of docs/ that copy-docs.mjs makes before each build.
DOCS_COPY = os.path.join(SITE, "src", "content", "docs")


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def check_links(folder):
    return subprocess.run([sys.executable, "-I", CHECK_LINKS, folder], capture_output=True, text=True)


def unpinned(package_path):
    """The dependencies of a package.json whose version is not a full major.minor.patch of digits."""
    dependencies = json.loads(read(package_path))["dependencies"]
    return sorted(name for name, version in dependencies.items() if not EXACT.fullmatch(version))


def visible_text(source):
    """The words a reader sees in an .astro file: no front matter, style, script, tag or comment."""
    source = re.sub(r"\A---\n.*?\n---\n", "", source, flags=re.S)
    # An output block holds what ws prints, not prose.
    source = re.sub(r"<(style|script|Out|pre)\b.*?</\1>|<!--.*?-->", " ", source, flags=re.S)
    source = re.sub(r"\{[^{}]*\}", " ", source)
    text = re.sub(r"<[^>]*>", " ", source)
    return " ".join(text.replace("&lt;", "<").replace("&gt;", ">").split())


def page_faults(text):
    """What breaks the writing rules of the site: a long sentence, an em dash or an emoji."""
    faults = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if len(sentence.split()) > 20:
            faults.append("more than 20 words: " + sentence)
    if "\u2014" in text:
        faults.append("an em dash")
    if re.search("[\u2600-\u27bf\U0001f300-\U0001faff]", text):
        faults.append("an emoji")
    return faults


def site_sources():
    """Every file of site/ that is written by hand: the pages, components and styles."""
    found = []
    for folder in ("src", "public"):
        for base, _, names in os.walk(os.path.join(SITE, folder)):
            if base.startswith(DOCS_COPY):
                continue
            found += [os.path.join(base, name) for name in names]
    return sorted(found) + [os.path.join(SITE, "astro.config.mjs"), os.path.join(SITE, "ec.config.mjs")]


# A URL that names another host: http(s):// or the protocol-relative //host/x.
OUTSIDE = r"(?:https?:)?//"
# The rel values of a link that makes the browser fetch a file.
FETCHED_RELS = ("stylesheet", "preload", "modulepreload", "prefetch", "preconnect", "dns-prefetch", "icon", "manifest")


def outside_faults(text):
    """The outside requests in the text of a source file: a src, srcset or poster, the href of a link that is
    fetched, an @import or a url() that names another host, by http(s):// or //host/. An <a href> is no request."""
    faults = []
    for found in re.finditer(r"\b(?:src|srcset|poster)\s*=\s*[\"']?\s*" + OUTSIDE + r"[^\s\"'>]*", text):
        faults.append("a request in " + found.group(0))
    for tag in re.findall(r"<link\b[^>]*>", text):
        rel = re.search(r"\brel\s*=\s*[\"']?([^\"'>]*)", tag)
        href = re.search(r"\bhref\s*=\s*[\"']?\s*(" + OUTSIDE + r"[^\s\"'>]*)", tag)
        if href and (not rel or any(word in FETCHED_RELS for word in rel.group(1).lower().split())):
            faults.append("a link to " + href.group(1))
    for tag in re.findall(r"<image\b[^>]*>", text):
        for found in re.finditer(r"\b(?:xlink:)?href\s*=\s*[\"']?\s*(" + OUTSIDE + r"[^\s\"'>]*)", tag):
            faults.append("an svg image to " + found.group(1))
    for found in re.finditer(r"url\(\s*[\"']?\s*" + OUTSIDE + r"[^\s\"')]*", text):
        faults.append("a request in " + found.group(0))
    for found in re.finditer(r"@import\b[^;\n]*", text):
        faults.append("an import: " + found.group(0))
    return faults


def component_commands(source):
    """The command lines of every lines={[...]} prop of an .astro file, one list per prop."""
    string = r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"|`((?:[^`\\]|\\.)*)`"
    return [["".join(parts) for parts in re.findall(string, body)]
            for body in re.findall(r"lines=\{\[(.*?)\]\}", source, flags=re.S)]


def command_faults(components, page):
    """Each command list of the components must be one sh block of the page, line for line."""
    blocks = [block.split("\n") for block in re.findall(r"```sh\n(.*?)\n```", page, flags=re.S)]
    return ["not a block of the page: %r" % lines for lines in components if lines not in blocks]


def luminance(color):
    parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    parts = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(first, second):
    light, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def tokens(css, theme):
    """The --werk-* values of :root, and for the light theme those of :root[data-theme='light'] over them."""
    found = dict(re.findall(r"--(werk-[a-z-]+):\s*(#[0-9a-f]{6})", re.search(r":root \{(.*?)\n\}", css, re.S).group(1)))
    if theme == "light":
        found.update(re.findall(r"--(werk-[a-z-]+):\s*(#[0-9a-f]{6})",
                                re.search(r":root\[data-theme='light'\] \{(.*?)\n\}", css, re.S).group(1)))
    return found


def site_job():
    match = re.search(r"^  site:\n((?:    .*\n|\n)*)", read(CI), re.M)
    return match.group(1) if match else ""


class SiteTest(unittest.TestCase):
    def test_check_links_passes_a_good_folder(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "index.html", '<a href="/a/">a</a> <a href="/a/#top">top</a> <h2 id="here">h</h2>'
                  '<a href="#here">here</a> <script src="/style.css"></script> <a href="https://example.com/">x</a>')
            write(root, "a/index.html", '<h1 id="top">A</h1> <a href="../">home</a>')
            write(root, "style.css", "")
            result = check_links(root)
        self.assertEqual((result.returncode, result.stdout), (0, "2 pages, 5 links, all found\n"))

    def test_check_links_finds_a_missing_page_and_anchor(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "a/index.html", '<a href="/b/">b</a> <a href="/c/#x">c</a> <a href="/c/#y">c</a>')
            write(root, "c/index.html", '<h1 id="y">C</h1>')
            result = check_links(root)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines(), ["a/index.html: /b/ is missing", "a/index.html: /c/#x is missing"])

    def test_check_links_reads_each_page_and_folder_exactly(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "a/b.html", '<h2 id="x">X</h2> <a href="#x">x</a> <link href="/style.css/">')
            write(root, "a/index.html", '<h1 id="y">A</h1>')
            write(root, "style.css", "")
            result = check_links(root)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines(), ["a/b.html: /style.css/ is missing"])

    def test_site_versions_are_pinned(self):
        package = json.loads(read(os.path.join(SITE, "package.json")))
        lock = json.loads(read(os.path.join(SITE, "package-lock.json")))
        self.assertEqual(sorted(package["dependencies"]), DEPENDENCIES)
        self.assertEqual(unpinned(os.path.join(SITE, "package.json")), [])
        with tempfile.TemporaryDirectory() as root:
            write(root, "package.json", json.dumps({"dependencies": {"astro": "7.5", "@astrojs/starlight": "0.43.3",
                                                                     "x": "^1.2.3", "y": "1.2.3-beta",
                                                                     "z": "7.5.1\n"}}))
            self.assertEqual(unpinned(os.path.join(root, "package.json")), ["astro", "x", "y", "z"])
        self.assertEqual(lock["lockfileVersion"], 3)
        self.assertEqual(lock["packages"][""]["dependencies"], package["dependencies"])
        # The validate job installs Claude Code with npm install -g; the site job installs from the lock only.
        self.assertIn("npm ci", site_job())
        self.assertNotIn("npm install", site_job())

    def test_site_holds_no_page(self):
        for folder, dirs, names in os.walk(SITE):
            dirs[:] = [name for name in dirs if name not in BUILT and os.path.join(folder, name) != DOCS_COPY]
            for name in names:
                with self.subTest(file=os.path.relpath(os.path.join(folder, name), SITE)):
                    self.assertFalse(name.endswith((".md", ".mdx")), "a page lives only in docs/")
        self.assertTrue(os.path.isfile(os.path.join(SITE, "public", "favicon.svg")))

    def test_prebuild_is_configured(self):
        package = json.loads(read(os.path.join(SITE, "package.json")))
        self.assertEqual(package["scripts"]["prebuild"], "node copy-docs.mjs")
        script = read(os.path.join(SITE, "copy-docs.mjs"))
        for path in ("../docs", "src/content/docs"):
            with self.subTest(path=path):
                self.assertIn(path, script)

    def test_sidebar_names_every_page(self):
        config = read(os.path.join(SITE, "astro.config.mjs"))
        for name in sorted(os.listdir(DOCS)):
            with self.subTest(entry=name):
                # The site serves docs/ under /docs/, so the home page owns /.
                if os.path.isdir(os.path.join(DOCS, name)):
                    self.assertIn("directory: 'docs/%s'" % name, config)
                elif name == "index.md":
                    self.assertIn("slug: 'docs'", config)  # the slug of docs/index.md is its folder
                elif name.endswith(".md"):
                    self.assertIn("'docs/%s'" % name[:-3], config)

    def test_home_page_is_there_and_holds_the_sections(self):
        home = read(os.path.join(SITE, "src", "pages", "index.astro"))
        self.assertIn("StarlightPage", home)
        for section in ("RunDemo", "HowItWorks", "Kits", "Rules", "Tools", "InstallCta", "Footer"):
            with self.subTest(section=section):
                self.assertIn("<%s />" % section, home)
        config = read(os.path.join(SITE, "astro.config.mjs"))
        for name in ("customCss", "SiteTitle", "Hero", "PageTitle"):
            with self.subTest(config=name):
                self.assertIn(name, config)
        # docs/ sits under /docs/ on the site, so the home page owns /.
        self.assertIn("join(ROOT, 'docs')", read(os.path.join(SITE, "copy-docs.mjs")))

    def test_home_text_follows_the_writing_rules(self):
        for path in site_sources():
            if path.endswith(".astro"):
                with self.subTest(file=os.path.relpath(path, SITE)):
                    self.assertEqual(page_faults(visible_text(read(path))), [])
        self.assertEqual(page_faults("One two. " + "word " * 21 + "end."), ["more than 20 words: " + "word " * 21 + "end."])
        self.assertEqual(page_faults("A \u2014 B"), ["an em dash"])
        self.assertEqual(page_faults("A \U0001f600"), ["an emoji"])

    def test_site_calls_nothing_outside(self):
        for path in site_sources():
            if path.endswith((".svg", ".png", ".woff2")):
                continue
            text = read(path)
            with self.subTest(file=os.path.relpath(path, SITE)):
                self.assertNotRegex(text, r"@font-face|@import|fonts\.(googleapis|gstatic)|<script[^>]+src=|<link[^>]+href=\"https?:")
                self.assertEqual(outside_faults(text), [])
                for match in re.finditer(r"https?://[^\s'\"`)<]+", text):
                    url = match.group(0)
                    if url.startswith("https://github.com/withastro/starlight"):
                        line = text[text.rfind("\n", 0, match.start()) + 1:text.find("\n", match.end())]
                        self.assertRegex(line.lstrip(), r"^(?://|/\*|\*)", url)
                    else:
                        self.assertTrue(url.startswith(("https://github.com/werk-dev/werk", "https://getwerk.dev",
                                                        "http://www.w3.org/2000/svg")), url)

    def test_source_check_finds_a_request_to_another_host(self):
        planted = {
            "a protocol-relative image": '<img src="//cdn.example/x.png">',
            "an absolute image": "<img src='https://cdn.example/x.png' alt=''>",
            "a protocol-relative script": '<script src=//cdn.example/x.js></script>',
            "a stylesheet": '<link rel="stylesheet" href="https://fonts.example/x.css">',
            "a protocol-relative stylesheet": '<link href="//fonts.example/x.css" rel="stylesheet">',
            "a preload": '<link rel="preload" href="//fonts.example/x.woff2" as="font">',
            "a url()": "a { background: url(//cdn.example/x.png); }",
            "a quoted url()": 'a { background: url( "https://cdn.example/x.png" ); }',
            "an @import": '@import "x.css";',
            "an @import url": "@import url(//fonts.example/x.css);",
            "a srcset": '<img srcset="//cdn.example/x.png 1x">',
            "an svg image href": '<svg><image href="//cdn.example/x.png" /></svg>',
            "an svg image xlink": '<svg><image xlink:href="https://cdn.example/x.png" /></svg>',
        }
        for name, text in planted.items():
            with self.subTest(fault=name):
                self.assertNotEqual(outside_faults(text), [])
        for name, text in {
            "a link to GitHub": '<a href="https://github.com/werk-dev/werk">x</a>',
            "a protocol-relative link": '<a href="//example.com/x">x</a>',
            "a canonical link": '<link rel="canonical" href="https://getwerk.dev/">',
            "a local image": '<img src="/x.png">',
            "a data url": "a { background: url(data:image/svg+xml,%3Csvg%3E%3C/svg%3E); }",
            "a local url": "a { background: url('/x.png'); }",
        }.items():
            with self.subTest(fine=name):
                self.assertEqual(outside_faults(text), [])

    def test_check_links_finds_a_request_to_another_host(self):
        planted = {
            "a protocol-relative image": '<img src="//cdn.example/x.png">',
            "an absolute stylesheet": '<link rel="stylesheet" href="https://fonts.example/x.css">',
            "a protocol-relative script": '<script src="//cdn.example/x.js"></script>',
            "a url() in a style": '<style>a { background: url(//cdn.example/x.png) }</style>',
            "an @import in a style": '<style>@import url("https://fonts.example/x.css");</style>',
            "a url() in a style attribute": '<p style="background: url(https://cdn.example/x.png)">x</p>',
            "a srcset": '<img srcset="/a.png 1x, //cdn.example/b.png 2x">',
            "an svg image href": '<svg><image href="//cdn.example/x.png" /></svg>',
            "an svg image xlink": '<svg><image xlink:href="https://cdn.example/x.png" /></svg>',
        }
        for name, html in planted.items():
            with self.subTest(fault=name), tempfile.TemporaryDirectory() as root:
                write(root, "index.html", html)
                result = check_links(root)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("index.html: ", result.stdout)
                self.assertIn("is an outside request", result.stdout)
        with tempfile.TemporaryDirectory() as root:
            write(root, "index.html", '<link rel="stylesheet" href="/s.css">')
            write(root, "s.css", "a { background: url(//cdn.example/x.png) }")
            result = check_links(root)
            self.assertEqual((result.returncode, result.stdout), (1, "s.css: //cdn.example/x.png is an outside request\n"))
        with tempfile.TemporaryDirectory() as root:
            write(root, "index.html", '<a href="https://github.com/werk-dev/werk">x</a> <a href="//example.com/x">y</a>'
                  '<link rel="canonical" href="https://getwerk.dev/"><img src="/s.svg">'
                  '<style>a { background: url(data:image/svg+xml,%3Csvg%3E) }</style>')
            write(root, "s.svg", "")
            result = check_links(root)
            self.assertEqual((result.returncode, result.stdout), (0, "1 pages, 1 links, all found\n"))

    def test_home_commands_are_blocks_of_the_first_five_minutes_page(self):
        page = read(os.path.join(DOCS, "first-five-minutes.md"))
        found = []
        for name in ("home/RunDemo.astro", "home/InstallCta.astro", "overrides/Hero.astro"):
            commands = component_commands(read(os.path.join(SITE, "src", "components", name)))
            self.assertTrue(commands, name)
            found += commands
        self.assertEqual(command_faults(found, page), [])
        self.assertIn(["mkdir first-workspace", "cd first-workspace", "claude"], found)
        self.assertIn(["/werk:new", "/werk:make"], found)
        self.assertIn(["claude plugin marketplace add werk-dev/werk", "claude plugin install werk@werk"], found)
        # The planted typo goes through the real extractor: one character of the install line changed, in each
        # of the three string forms, with the marketplace line left as it is.
        cta = read(os.path.join(SITE, "src", "components", "home", "InstallCta.astro"))
        self.assertIn("install werk@werk", cta)
        for quote in ("'", '"', "`"):
            with self.subTest(quote=quote):
                source = "lines={[%sclaude plugin marketplace add werk-dev/werk%s, %sclaude plugin install werk@werx%s]}" % (
                    quote, quote, quote, quote)
                self.assertEqual(component_commands(source),
                                 [["claude plugin marketplace add werk-dev/werk", "claude plugin install werk@werx"]])
                self.assertEqual(len(command_faults(component_commands(source), page)), 1)
        typo = component_commands(cta.replace("install werk@werk", "install werk@werx"))
        self.assertEqual(len(command_faults(typo, page)), 1)

    def test_how_it_works_describes_a_check_as_the_check_page_does(self):
        steps = read(os.path.join(SITE, "src", "components", "home", "HowItWorks.astro"))
        check = read(os.path.join(DOCS, "commands", "check.md"))
        self.assertIn("A pass locks the run folder", check)
        self.assertIn("A pass locks the run folder", steps)
        self.assertIn("ws check writes the verdict of a stage for a run", steps)
        self.assertIn("waits for a person", steps)
        self.assertIn("A reopen writes fail: reopened and unlocks it", steps)
        self.assertNotIn("A check closes each stage", steps)
        self.assertNotIn("pass or reopen", steps)

    def test_header_has_the_four_links_and_a_theme_switch_on_the_phone_home(self):
        config = read(os.path.join(SITE, "astro.config.mjs"))
        self.assertIn("Header: './src/components/overrides/Header.astro'", config)
        header = read(os.path.join(SITE, "src", "components", "overrides", "Header.astro"))
        for label, href in (("Docs", "/docs/"), ("Kits", "/docs/kits/blank/"), ("Commands", "/docs/commands/brief/"),
                            ("Skills", "/docs/skills/adopt/")):
            with self.subTest(href=href):
                self.assertIn("['%s', '%s']" % (label, href), header)
        self.assertIn("ThemeSelect", header)
        self.assertIn("hasSidebar", header)
        # Design 8: the links in the middle, Search on the right beside the theme switch.
        self.assertLess(header.index('<nav class="werk-nav"'), header.index("<Search />"))
        self.assertLess(header.index("<Search />"), header.index("<ThemeSelect />"))
        # On a phone the four links have their own name, so they are not taken for Starlight's sidebar button.
        self.assertIn("<summary>Sections</summary>", header)
        self.assertNotIn("<summary>Menu</summary>", header)

    def test_header_override_carries_starlights_license_notice(self):
        path = os.path.join(SITE, "src", "components", "overrides", "Header.astro")
        header = read(path)
        front = header.split("\n---\n")[0]
        comment = front[front.index("/*"):front.index("*/")]
        notice = "\n".join(re.sub(r"^ ?\* ?", "", line) for line in comment.splitlines())
        for part in ("MIT License", "Copyright (c) 2023 [Astro contributors]", "Permission is hereby granted, free of charge",
                     "The above copyright notice and this permission notice shall be included in all",
                     'THE SOFTWARE IS PROVIDED "AS IS"'):
            with self.subTest(part=part):
                self.assertIn(part, notice)
        license_path = os.path.join(SITE, "node_modules", "@astrojs", "starlight", "LICENSE")
        if os.path.isfile(license_path):  # an npm install is not needed to run the other checks
            self.assertIn(read(license_path).strip(), notice)
        credits = read(os.path.join(ROOT, "CREDITS.md"))
        section = credits.split("## Starlight", 1)[1].split("\n## ", 1)[0]
        self.assertIn("MIT license", section)
        self.assertIn("site/src/components/overrides/Header.astro", section)

    def test_header_keeps_the_theme_switch_from_800px_up(self):
        header = read(os.path.join(SITE, "src", "components", "overrides", "Header.astro"))
        # Search shrinks: no fixed width, a clamp with a minimum.
        search = re.search(r"\.werk-search \{([^}]*)\}", header)
        self.assertTrue(search)
        self.assertNotRegex(search.group(1), r"width:\s*\d+(\.\d+)?rem;")
        self.assertRegex(search.group(1), r"width:\s*clamp\(")
        # Below 1000px (62.5rem) the four links are in the Sections menu; from there up they sit in the header.
        wide = re.search(r"@media \(min-width: 62\.5rem\) \{(.*?)\n\t\}", header, re.S)
        self.assertTrue(wide)
        self.assertRegex(wide.group(1), r"\.werk-nav \{[^}]*display:\s*flex")
        self.assertRegex(wide.group(1), r"\.werk-phone \{[^}]*display:\s*none")
        # The theme switch of the right group shows from 50rem (md), and the phone copy of it only below that.
        self.assertIn('class="sl-hidden md:sl-flex print:hidden right-group"', header)
        # Every header item is pinned to row 1, or the grid puts the Sections button on a second row.
        for item in (".title-wrapper", ".werk-phone", ".werk-search", ".right-group", ".werk-nav"):
            with self.subTest(item=item):
                self.assertRegex(header, re.escape(item) + r" \{[^}]*grid-area:\s*1 / [1-4];")
        self.assertIn("werk-phone-theme", header)
        self.assertRegex(header, r"@media \(min-width: 50rem\) \{[^@]*\.werk-phone-theme \{[^}]*display:\s*none")

    def test_focus_ring_on_the_command_block_has_three_to_one(self):
        theme = read(os.path.join(SITE, "src", "styles", "theme.css"))
        home = read(os.path.join(SITE, "src", "styles", "home.css"))
        code = read(os.path.join(SITE, "src", "styles", "code.css"))
        for name, css, selector in (("home", home, ".werk-copy:focus-visible"),
                                    ("docs", code, ".expressive-code button:focus-visible")):
            match = re.search(re.escape(selector) + r" \{[^}]*outline: 2px solid var\(--(werk-[a-z-]+)\)", css)
            self.assertTrue(match, name)
            for mode in ("light", "dark"):
                with self.subTest(block=name, theme=mode):
                    values = tokens(theme, mode)
                    self.assertGreaterEqual(contrast(values[match.group(1)], values["werk-code"]), 3)
        self.assertLess(contrast("#4f35d2", "#1d1a3b"), 3)  # the old ring, violet on the light panel

    def test_copy_button_selects_the_command_when_the_clipboard_fails(self):
        script = read(os.path.join(SITE, "src", "components", "home", "Cmd.astro"))
        self.assertIn("selectAllChildren", script)
        # The fallback names the key of the platform: Command+C on macOS, Ctrl+C elsewhere.
        self.assertIn("navigator.platform", script)
        self.assertIn("Command+C", script)
        self.assertIn("Ctrl+C", script)
        self.assertNotIn("'Press Ctrl+C'", script)
        # A screen reader hears the result: a polite status region that the script fills.
        self.assertRegex(script, r'role="status"[^>]*aria-live="polite"|aria-live="polite"[^>]*role="status"')
        self.assertIn("status.textContent", script)

    def test_site_job(self):
        job = site_job()
        for part in ("npm ci", "ASTRO_TELEMETRY_DISABLED", "check_links.py", "upload-artifact"):
            with self.subTest(part=part):
                self.assertIn(part, job)
        for folder, _, names in os.walk(os.path.join(ROOT, ".github")):
            for name in names:
                text = read(os.path.join(folder, name)).lower()
                for word in ("pages", "deploy", "gh-pages"):
                    with self.subTest(file=name, word=word):
                        self.assertNotIn(word, text)
        for folder, dirs, names in os.walk(ROOT):
            dirs[:] = [name for name in dirs if name != ".git" and name not in BUILT]
            self.assertNotIn("CNAME", names, folder)


if __name__ == "__main__":
    unittest.main()
