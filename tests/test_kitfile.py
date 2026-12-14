import hashlib
import json
import os
import unittest
from unittest import mock

from helpers import PLUGIN, SOFTWARE_KIT, TmpCase, make_kits

from werk import kitfile, paths

BLANK_SHA256 = "dd529b7bff931c2005f7d46b2b6e0ffe12c193871a4a495fcfc66c28db846753"


class InstalledKitTest(unittest.TestCase):
    def test_blank_kit_json_bytes_unchanged(self):
        with open(os.path.join(PLUGIN, "kits", "blank", "kit.json"), "rb") as handle:
            self.assertEqual(hashlib.sha256(handle.read()).hexdigest(), BLANK_SHA256)

    def test_blank_loads_with_defaults(self):
        kit = kitfile.load("blank")
        self.assertEqual(kit["name"], "blank")
        self.assertEqual(kit["review_stage"], "")
        self.assertEqual(kit["hard_rules"], [])
        self.assertEqual(kit["guard"], [])
        self.assertEqual(set(kit), set(kitfile.KEYS))

    def test_every_installed_kit_has_no_problems(self):
        for name in paths.kits():
            with self.subTest(kit=name):
                self.assertEqual(kitfile.problems(paths.load_kit(name), name), [])


class FixtureKitTest(TmpCase):
    def refused(self, words, **overrides):
        """The fixture software kit with overrides gives one problem naming words."""
        with mock.patch.object(paths, "KITS_DIR", make_kits(**overrides)):
            problems = kitfile.problems(paths.load_kit("software"), "software")
            self.assertEqual(len(problems), 1, problems)
            self.assertIn(words, problems[0])
            self.assertTrue(problems[0].endswith("Next: fix kits/software/kit.json"), problems[0])
            with self.assertRaises(paths.KitError) as caught:
                kitfile.load("software")
            self.assertEqual(str(caught.exception), problems[0])

    def tool(self, **changes):
        tool = dict(SOFTWARE_KIT["tools"][0], **changes)
        return [{key: value for key, value in tool.items() if value is not None}]

    def rule(self, **changes):
        rule = dict(SOFTWARE_KIT["guard"][0], **changes)
        return [{key: value for key, value in rule.items() if value is not None}]

    def test_fixture_kit_loads(self):
        with mock.patch.object(paths, "KITS_DIR", make_kits()):
            kit = kitfile.load("software")
            self.assertEqual(kit["review_stage"], "05_ship")
            self.assertEqual(kitfile.contract("software", "01_spec"), "# {{title}}: 01_spec\n")
            self.assertIsNone(kitfile.contract("software", "06_x"))
            self.assertIsNone(kitfile.contract("blank", "01_spec"))
            self.assertEqual(kitfile.shared_files("software"), ["checks.md"])
            self.assertEqual(kitfile.shared_files("blank"), [])
            self.assertEqual(kitfile.folder("software"), os.path.join(paths.KITS_DIR, "software"))

    def test_unknown_key_refused(self):
        self.refused('"stage"', stages=None, stage=SOFTWARE_KIT["stages"], review_stage="")

    def test_name_must_equal_folder(self):
        self.refused("software", name="media")

    def test_four_questions_refused(self):
        self.refused("questions", questions=["a?", "b?", "c?", "d?"])

    def test_three_hard_rules_refused(self):
        self.refused("hard_rules", hard_rules=["one", "two", "three"])

    def test_review_stage_must_be_a_kit_stage(self):
        self.refused("06_x", review_stage="06_x")

    def test_protected_dot_dot_refused(self):
        self.refused("..", protected=["../outside"])

    def test_tool_without_probe_refused(self):
        self.refused('"probe"', tools=self.tool(probe=None))

    def test_tool_without_reason_refused(self):
        self.refused('"reason"', tools=self.tool(reason=None))

    def test_tool_without_install_refused(self):
        self.refused('"install"', tools=self.tool(install=None))

    def test_guard_rule_without_what_refused(self):
        self.refused('"what"', guard=self.rule(what=None))

    def test_guard_rule_without_why_refused(self):
        self.refused('"why"', guard=self.rule(why=None))

    def test_guard_letters_must_be_letters(self):
        self.refused('"letters"', guard=self.rule(letters="f-"))

    def test_invalid_json_raises_kit_error(self):
        kits = make_kits()
        with open(os.path.join(kits, "software", "kit.json"), "w", encoding="utf-8") as handle:
            handle.write('{"name": "software",')
        with mock.patch.object(paths, "KITS_DIR", kits):
            with self.assertRaises(paths.KitError) as caught:
                kitfile.load("software")
        self.assertIn("not valid JSON", str(caught.exception))
        self.assertTrue(str(caught.exception).endswith("Next: fix kits/software/kit.json"))

    def test_stage_without_job_refused(self):
        stages = [dict(stage) for stage in SOFTWARE_KIT["stages"]]
        del stages[0]["job"]
        self.refused('"job"', stages=stages)

    def test_loaded_guard_rule_has_all_nine_keys(self):
        rule = {"program": "git", "what": "A force push", "why": "it rewrites history", "next": "git push"}
        with mock.patch.object(paths, "KITS_DIR", make_kits(guard=[rule])):
            loaded = kitfile.load("software")["guard"]
        self.assertEqual(loaded, [dict(rule, subcommand="", value_options=[], words=[], prefixes=[],
                                       letters="")])
        self.assertEqual(len(loaded[0]), 9)

    def test_not_an_object_refused(self):
        self.assertEqual(len(kitfile.problems([], "blank")), 1)


if __name__ == "__main__":
    unittest.main()
