import argparse
import json
import os
import re

from helpers import PLUGIN, TmpCase

from werk import cli, plan

SKILLS = ("new", "adopt", "make", "doctor", "status", "tools")
HEADINGS = ("## Reads", "## Produces", "## Done when", "## Stop and ask when")
MAX_BYTES = 8000
EM_DASH = chr(0x2014)
MUST_NAME = {
    "new": ("ws new", "--dry-run", "ws doctor", "existing_docs", "project scope"),
    "adopt": ("ws new --adopt",),
    "make": ("ws make", "empty or taken"),
    "doctor": ("ws doctor",),
    "status": ("ws brief",),
    "tools": ("ask",),
}


def read(name):
    with open(os.path.join(PLUGIN, "skills", name, "SKILL.md"), encoding="utf-8") as handle:
        return handle.read()


def real_commands():
    """The sub-commands of ws, taken from the program itself."""
    for action in cli.build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction):
            return set(action.choices)
    raise AssertionError("ws has no sub-commands")


def frontmatter(text):
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    return dict(line.split(": ", 1) for line in match.group(1).splitlines()) if match else {}


class SkillsTest(TmpCase):
    def test_six_skills_exist(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                self.assertTrue(os.path.isfile(os.path.join(PLUGIN, "skills", name, "SKILL.md")))
        self.assertEqual(sorted(os.listdir(os.path.join(PLUGIN, "skills"))), sorted(SKILLS))

    def test_each_has_frontmatter_name_and_description(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                front = frontmatter(read(name))
                self.assertEqual(front.get("name"), name)
                self.assertRegex(front.get("description", ""), r'^"[^"]+"$')

    def test_each_has_four_headings_in_order(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                lines = read(name).splitlines()
                places = [lines.index(heading) for heading in HEADINGS]
                self.assertEqual(places, sorted(places))
                self.assertIn("## Steps", lines)
                self.assertLess(lines.index("## Steps"), places[0])

    def test_each_under_8000_bytes(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                self.assertLess(len(read(name).encode("utf-8")), MAX_BYTES)

    def test_no_skill_names_a_command_ws_does_not_have(self):
        real = real_commands()
        for name in SKILLS:
            with self.subTest(skill=name):
                named = set(re.findall(r"(?<![\w/.-])ws ([a-z][\w-]*)", read(name)))
                self.assertEqual(named - real, set())

    def test_no_bare_werk_command(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                text = read(name)
                code = re.findall(r"`([^`\n]+)`", text)
                code += [line for line in text.splitlines() if line.startswith("    ")]
                for piece in code:
                    self.assertNotRegex(piece.strip(), r"^(\$ )?werk(\s|$)")
                self.assertNotRegex(text, r"\|\s*werk\s")

    def test_each_skill_names_its_commands(self):
        for name, wanted in MUST_NAME.items():
            for phrase in wanted:
                with self.subTest(skill=name, phrase=phrase):
                    self.assertIn(phrase, read(name))

    def test_no_em_dash(self):
        for name in SKILLS:
            with self.subTest(skill=name):
                self.assertNotIn(EM_DASH, read(name))

    def test_new_asks_kit_questions_before_proposing_stages(self):
        steps = read("new").split("## Steps")[1].split("## The plan file")[0]
        self.assertLess(steps.index("kit's own questions"), steps.index("Turn the answers into stages"))

    def test_new_decides_git_with_rev_parse_and_branches(self):
        text = read("new")
        self.assertIn("rev-parse --is-inside-work-tree", text)
        self.assertNotIn(".git folder", text)
        self.assertIn("switch -c", text)
        self.assertIn("never build on the default branch", text.lower())

    def test_new_passes_an_absolute_dir_and_changes_folder_after_the_build(self):
        steps = read("new").split("## Steps")[1].split("## The plan file")[0]
        preview = next(line for line in steps.splitlines() if "--dry-run" in line)
        build = next(line for line in steps.splitlines() if "Build. Run" in line)
        self.assertIn('--dir "<absolute path>" --dry-run', preview)
        self.assertIn('--dir "<absolute path>"', build)
        self.assertIn('git -C "<absolute path>"', steps)
        self.assertNotRegex(steps, r'(?<!")<(absolute path|plan)>|<(absolute path|plan)>(?!")')
        self.assertGreater(steps.index("change into the folder"), steps.index(build))

    def test_new_and_tools_read_the_kit_with_the_read_tool(self):
        for name in ("new", "tools"):
            with self.subTest(skill=name):
                text = read(name)
                self.assertIn("Read tool", text)
                self.assertIn("../../kits/blank/kit.json", text)

    def test_new_keeps_the_first_process_step(self):
        steps = read("new").split("## Steps")[1].split("## The plan file")[0]
        step = next(line for line in steps.splitlines() if "Process steps" in line)
        self.assertIn("Keep the first step", step)

    def test_new_names_the_plan_file_for_the_person_to_delete(self):
        steps = read("new").split("## Steps")[1].split("## The plan file")[0]
        line = next(line for line in steps.splitlines() if "last message" in line)
        self.assertIn("plan file", line)
        self.assertIn("do not delete it yourself", line)

    def test_new_names_the_plan_path_once(self):
        steps = read("new").split("## Steps")[1].split("## The plan file")[0]
        self.assertEqual(steps.count("/tmp/werk-plan.json"), 1)
        self.assertGreaterEqual(steps.count('ws new "<plan>"'), 2)

    def test_status_names_the_warning_where_brief_prints_it(self):
        text = read("status")
        steps = text.split("## Steps")[1].split("## Reads")[0]
        line = next(line for line in steps.splitlines() if "workspace.json is unreadable" in line)
        self.assertIn("first line", line)
        self.assertNotIn('"Needs you" holds', text)

    def test_status_offers_no_reopen_for_a_review_item(self):
        text = read("status")
        review = [line for line in text.splitlines() if line.startswith('4. ')]
        self.assertEqual(len(review), 1)
        self.assertNotIn("--reopen", review[0])
        self.assertRegex(text, r"--reopen[^\n]*already passed")

    def test_plan_example_in_new_skill_is_a_valid_plan(self):
        block = re.search(r"```json\n(.*?)\n```", read("new"), re.S)
        self.assertIsNotNone(block)
        self.assertEqual(plan.validate_plan(json.loads(block.group(1))), [])
