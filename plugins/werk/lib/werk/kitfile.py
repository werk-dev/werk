"""kit.json: loading it with its defaults and listing its problems; the kit's own folders."""
import glob
import os
import re
from typing import Optional

from werk import paths, runs

DEFAULTS = {"run_word": "run", "questions": [], "stages": [], "protected": [], "rendered": [],
            "review_artifact": "", "review_stage": "", "hard_rules": [], "tools": [], "guard": []}
KEYS = ("name",) + tuple(DEFAULTS)
MAX_QUESTIONS = 3
MAX_HARD_RULES = 2
MAX_STAGES = 9
TOOL_TEXT = ("name", "probe", "reason")
STAGE_KEYS = ("title", "job")
GUARD_TEXT = ("program", "what", "why", "next")
GUARD_DEFAULTS = {"subcommand": "", "value_options": [], "words": [], "prefixes": [], "letters": ""}
GUARD_LISTS = ("value_options", "words", "prefixes")
GUARD_KEYS = GUARD_TEXT + tuple(GUARD_DEFAULTS)
# The files ws new writes into _shared/ itself; a kit's shared file may not take one of these names.
BUILT_IN_SHARED = ("preferences.md", "werk.md", "setup-answers.md")
SHARED_NAME = r"[a-z0-9][a-z0-9-]*\.md"
# A kit's tools/ scripts go into _tools/ beside the scripts ws new writes there itself.
TOOL_NAME = r"[a-z0-9][a-z0-9-]*\.py"
VENDOR_TOOLS = ("links.py", "index.py")


def _text(value):
    # type: (object) -> bool
    return isinstance(value, str) and bool(value.strip())


def _text_list(value, most=None):
    # type: (object, Optional[int]) -> bool
    return (isinstance(value, list) and all(_text(item) for item in value)
            and (most is None or len(value) <= most))


def stage_folders(stages):
    # type: (list) -> list
    return ["%02d_%s" % (number, runs.slugify(stage["title"])) for number, stage in enumerate(stages, 1)]


def folder(name):
    # type: (str) -> str
    return os.path.join(paths.KITS_DIR, name)


def contract(name, stage_folder):
    # type: (str, str) -> Optional[str]
    """The text of contracts/<stage_folder>.md in the kit, or None when it has none."""
    try:
        with open(os.path.join(folder(name), "contracts", stage_folder + ".md"), encoding="utf-8") as handle:
            return handle.read()
    except FileNotFoundError:
        return None


def shared_files(name):
    # type: (str) -> list
    shared = os.path.join(folder(name), "shared")
    return sorted(os.path.basename(path) for path in glob.glob(os.path.join(glob.escape(shared), "*.md"))
                  if os.path.isfile(path))


def tool_scripts(name):
    # type: (str) -> list
    """Every entry of the kit's tools/ folder, sorted, but hidden names and __pycache__; [] without one."""
    try:
        entries = os.listdir(os.path.join(folder(name), "tools"))
    except (FileNotFoundError, NotADirectoryError):
        return []
    return sorted(entry for entry in entries if not entry.startswith(".") and entry != "__pycache__")


def _object_problems(where, item, text_keys, known):
    # type: (str, object, tuple, tuple) -> list
    """(what, why) pairs: item is an object with only known keys and non-empty text in text_keys."""
    if not isinstance(item, dict):
        return [("%s is not an object" % where, "it is %r" % (item,))]
    found = [('%s has an unknown key "%s"' % (where, key), "the keys are %s" % ", ".join(known))
             for key in item if key not in known]
    found += [('%s has no "%s"' % (where, key), '"%s" must be non-empty text' % key)
              for key in text_keys if not _text(item.get(key))]
    return found


def _stage_problems(stages):
    # type: (object) -> list
    if not isinstance(stages, list) or len(stages) > MAX_STAGES:
        return [('"stages" is not a list of at most %d stages' % MAX_STAGES, "it is %r" % (stages,))]
    found, seen = [], set()
    for number, stage in enumerate(stages, 1):
        where = "Stage %d" % number
        found += _object_problems(where, stage, STAGE_KEYS, STAGE_KEYS)
        title = stage.get("title") if isinstance(stage, dict) else None
        if _text(title):
            slug = runs.slugify(title)
            if not slug or slug in seen:
                found.append(("%s %r gives no folder name of its own" % (where, title),
                              "each title needs a letter or digit and a different folder name"))
            seen.add(slug)
    return found


def _tool_problems(tools):
    # type: (object) -> list
    if not isinstance(tools, list):
        return [('"tools" is not a list', "it is %r" % (tools,))]
    found = []
    for number, tool in enumerate(tools, 1):
        where = "Tool %d" % number
        found += _object_problems(where, tool, TOOL_TEXT, TOOL_TEXT + ("required", "install"))
        if not isinstance(tool, dict):
            continue
        if not isinstance(tool.get("required"), bool):
            found.append(('%s has no "required"' % where, '"required" must be true or false'))
        install = tool.get("install")
        if not isinstance(install, dict) or not all(_text(v) for v in install.values()):
            found.append(('%s has no "install"' % where,
                          '"install" must be an object of install lines, one per system'))
    return found


def _guard_problems(guard):
    # type: (object) -> list
    if not isinstance(guard, list):
        return [('"guard" is not a list', "it is %r" % (guard,))]
    found = []
    for number, rule in enumerate(guard, 1):
        where = "Guard rule %d" % number
        found += _object_problems(where, rule, GUARD_TEXT, GUARD_KEYS)
        if not isinstance(rule, dict):
            continue
        if not isinstance(rule.get("subcommand", ""), str):
            found.append(('"subcommand" of %s is not text' % where.lower(), '"" means any'))
        for key in GUARD_LISTS:
            if not _text_list(rule.get(key, [])):
                found.append(('"%s" of %s is not a list of text' % (key, where.lower()),
                              "it is %r" % (rule[key],)))
        letters = rule.get("letters", "")
        if not isinstance(letters, str) or not re.fullmatch(r"[A-Za-z]*", letters):
            found.append(('"letters" of %s holds more than letters' % where.lower(),
                          "%r must hold ASCII letters only" % (letters,)))
    return found


def _key_problems(data, name):
    # type: (dict, str) -> list
    """(what, why) pairs for every key of the contract, in its order."""
    found = [('kit.json has an unknown key "%s"' % key, "the keys are %s" % ", ".join(KEYS))
             for key in data if key not in KEYS]
    if data.get("name") != name:
        found.append(('"name" is %r' % (data.get("name"),), "it must equal the kit's folder, %s" % name))
    kit = dict(DEFAULTS, **data)
    if not isinstance(kit["run_word"], str) or not re.fullmatch(r"[a-z]+", kit["run_word"]):
        found.append(('"run_word" is %r' % (kit["run_word"],), "it must be one lower-case word"))
    if not _text_list(kit["questions"], MAX_QUESTIONS):
        found.append(('"questions" is not a list of at most %d questions' % MAX_QUESTIONS,
                      "it is %r" % (kit["questions"],)))
    stage_found = _stage_problems(kit["stages"])
    found += stage_found
    for key in ("protected", "rendered"):
        value = kit[key]
        if not isinstance(value, list) or not all(paths.is_relative_path(e) for e in value):
            found.append(('"%s" is not a list of relative paths' % key,
                          '%r must name folders in the workspace, with no empty or ".." part' % (value,)))
    if not isinstance(kit["review_artifact"], str):
        found.append(('"review_artifact" is not text', "it is %r" % (kit["review_artifact"],)))
    titled = isinstance(kit["stages"], list) and all(
        isinstance(stage, dict) and _text(stage.get("title")) for stage in kit["stages"])
    folders = stage_folders(kit["stages"]) if titled else []
    if kit["review_stage"] != "" and kit["review_stage"] not in folders:
        found.append(('"review_stage" is %r' % (kit["review_stage"],),
                      'it must be "" or one of the kit\'s stages: %s' % (", ".join(folders) or "none")))
    if not _text_list(kit["hard_rules"], MAX_HARD_RULES):
        found.append(('"hard_rules" is not a list of at most %d rules' % MAX_HARD_RULES,
                      "it is %r" % (kit["hard_rules"],)))
    return found + _tool_problems(kit["tools"]) + _guard_problems(kit["guard"])


def problems(data, name):
    # type: (object, str) -> list
    """Every problem with a kit's kit.json, its shared file names and its tool scripts, each in the
    failure shape."""
    nxt = "fix kits/%s/kit.json" % name
    if not isinstance(data, dict):
        return [paths.fail("kits/%s/kit.json is not usable" % name, "it is not a JSON object", nxt)]
    found = [paths.fail(what, why, nxt) for what, why in _key_problems(data, name)]
    return found + [paths.fail(what, why, "rename kits/%s/shared/%s" % (name, file_name))
                    for file_name, what, why in _shared_problems(name)] + [
        paths.fail(what, why, "rename kits/%s/tools/%s" % (name, entry))
        for entry, what, why in _tool_script_problems(name)]


def _shared_problems(name):
    # type: (str) -> list
    """(file name, what, why) for each shared file whose name ws new cannot copy and link safely."""
    found = []
    for file_name in shared_files(name):
        if not re.fullmatch(SHARED_NAME, file_name):
            found.append((file_name, "The shared file %r has a name Werk cannot link" % file_name,
                          "a shared file name is lower-case letters, digits and dashes, then .md"))
        elif file_name in BUILT_IN_SHARED:
            found.append((file_name, "The shared file %s would replace the workspace's own" % file_name,
                          "ws new writes %s into _shared/ itself" % ", ".join(BUILT_IN_SHARED)))
    return found


def _tool_script_problems(name):
    # type: (str) -> list
    """(entry, what, why) for each entry of tools/ that ws new cannot copy into _tools/."""
    found = []
    tools = os.path.join(folder(name), "tools")
    for entry in tool_scripts(name):
        if not os.path.isfile(os.path.join(tools, entry)):
            found.append((entry, "The tool script %r is not a file" % entry, "tools/ holds only scripts"))
        elif not re.fullmatch(TOOL_NAME, entry):
            found.append((entry, "The tool script %r has a name Werk cannot copy" % entry,
                          "a tool script name is lower-case letters, digits and dashes, then .py"))
        elif entry in VENDOR_TOOLS:
            found.append((entry, "The tool script %s would replace one Werk writes itself" % entry,
                          "ws new writes %s into _tools/ itself" % " and ".join(VENDOR_TOOLS)))
    return found


def load(name):
    # type: (str) -> dict
    """The kit's kit.json with the defaults under it. Raises paths.KitError with the first problem."""
    try:
        data = paths.load_kit(name)
    except ValueError as error:  # JSONDecodeError, UnicodeDecodeError
        raise paths.KitError(paths.fail("kits/%s/kit.json is not valid JSON" % name,
                                        "%s: %s" % (type(error).__name__, error),
                                        "fix kits/%s/kit.json" % name))
    found = problems(data, name)
    if found:
        raise paths.KitError(found[0])
    kit = {key: (list(value) if isinstance(value, list) else value) for key, value in DEFAULTS.items()}
    kit.update(data)
    kit["guard"] = [dict({key: (list(value) if isinstance(value, list) else value)
                          for key, value in GUARD_DEFAULTS.items()}, **rule) for rule in kit["guard"]]
    return kit
