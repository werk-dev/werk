"""The plan file ws new reads: loading it and listing its problems."""
import json
import os

from werk import kitfile, paths, runs

MAX_STAGES = 9
PLAN_KEYS = ("kit", "name", "purpose", "stages", "protected", "answers", "existing_docs", "checks")
ANSWER_KEYS = ("question", "answer")
CHECK_KEYS = ("name", "command")
MAX_CHECKS = 9
PLAN_NEXT = "fix the plan file, then run ws new <plan file> again"


def _join(base, rel):
    # type: (str, str) -> str
    return os.path.join(base, *rel.split("/"))


def _problem(what, why):
    # type: (str, str) -> str
    return paths.fail(what, why, PLAN_NEXT)


def _text(value):
    # type: (object) -> bool
    return isinstance(value, str) and bool(value.strip())


def _unknown_keys(where, item, known):
    # type: (str, dict, tuple) -> list
    return [_problem("%s has an unknown key %r" % (where, key), "the keys are %s" % ", ".join(known))
            for key in item if key not in known]


def _entry_problems(where, item, required, optional=()):
    # type: (str, object, tuple, tuple) -> list
    """Problems with an object: required keys are non-empty strings, optional ones any string."""
    if not isinstance(item, dict):
        return [_problem("%s is not an object" % where, "it is %r" % (item,))]
    problems = _unknown_keys(where, item, required + optional)
    for key in required:
        if not _text(item.get(key)):
            problems.append(_problem('%s has no "%s"' % (where, key),
                                     '"%s" must be a non-empty string' % key))
    for key in optional:
        if key in item and not isinstance(item[key], str):
            problems.append(_problem('"%s" of %s is not text' % (key, where.lower()),
                                     "it is %r" % (item[key],)))
    return problems


def _text_list(plan, key):
    # type: (dict, str) -> tuple
    """(the list when it is a list of non-empty strings, else [], the problems)."""
    value = plan.get(key, [])
    if not isinstance(value, list):
        return [], [_problem('"%s" is not a list' % key, "the plan gives %r" % (value,))]
    problems = [_problem('Entry %d of "%s" is not a non-empty string' % (number, key),
                         "it is %r" % (item,))
                for number, item in enumerate(value, 1) if not _text(item)]
    return ([] if problems else value), problems


def _stage_problems(stages):
    # type: (object) -> list
    if not isinstance(stages, list) or not stages:
        return [_problem("The plan has no stages", "a workspace needs at least one stage")]
    if len(stages) > MAX_STAGES:
        return [_problem("The plan has %d stages" % len(stages),
                         "at most %d fit the two-digit numbering" % MAX_STAGES)]
    problems, seen = [], {}
    for number, stage in enumerate(stages, 1):
        problems += _entry_problems("Stage %d" % number, stage, ("title",), ("job",))
        title = stage.get("title") if isinstance(stage, dict) else None
        if not _text(title):
            continue
        slug = runs.slugify(title)
        if not slug:
            problems.append(_problem("The stage title %r gives no folder name" % (title,),
                                     "a title needs at least one letter or digit"))
        elif slug in seen:
            problems.append(_problem("The stage titles %r and %r give the same folder name"
                                     % (seen[slug], title), "both become %s" % slug))
        else:
            seen[slug] = title
    return problems


def _check_problems(checks):
    # type: (object) -> list
    if len(checks) > MAX_CHECKS:
        return [_problem('"checks" holds %d checks' % len(checks), "at most %d fit" % MAX_CHECKS)]
    problems, seen = [], set()
    for number, item in enumerate(checks, 1):
        where = "Check %d" % number
        found = _entry_problems(where, item, CHECK_KEYS)
        problems += found
        if found:
            continue
        name, command = item["name"], item["command"]
        if runs.slugify(name) != name:
            problems.append(_problem("The check name %r is not a slug" % name,
                                     "use lower-case letters, digits and dashes, such as %r"
                                     % (runs.slugify(name) or "test",)))
        elif name in seen:
            problems.append(_problem("Two checks are named %s" % name, "each check needs its own name"))
        seen.add(name)
        if paths.one_line(command) != command:
            problems.append(_problem("The command of check %s is not one line" % name,
                                     "a command holds no line break or control character"))
        if "`" in command:
            problems.append(_problem("The command of check %s holds a backtick" % name,
                                     "the checks table writes each command between backticks"))
    return problems


def _kit_problems(plan):
    # type: (dict) -> list
    """The kit's own problems, then what the kit asks of the plan: checks and fixed stages."""
    name = plan["kit"]
    try:
        kit = kitfile.load(name)
    except paths.KitError as error:
        return [str(error)]
    checks = plan.get("checks", [])
    if not isinstance(checks, list):
        checks = None  # validate_plan names a checks of the wrong type, whatever the kit
    has_table = "checks.md" in kitfile.shared_files(name)
    problems = []
    if checks is None:
        pass
    elif not has_table and checks:
        problems.append(_problem('The plan has "checks"', "the %s kit has no checks table" % name))
    elif has_table and not checks:
        problems.append(_problem('The plan has no "checks"', "the %s kit needs at least one command" % name))
    if checks:
        problems += _check_problems(checks)
    if os.path.isdir(os.path.join(kitfile.folder(name), "contracts")) and not _stage_problems(plan.get("stages")):
        fixed = kitfile.stage_folders(kit["stages"])
        if kitfile.stage_folders(plan["stages"]) != fixed:
            problems.append(_problem("The plan's stages are not the kit's",
                                     "the %s kit's stages are fixed: %s" % (name, ", ".join(fixed))))
    return problems


def validate_plan(plan, repo="."):
    # type: (dict, str) -> list
    """Every problem with the plan, each in the failure shape. existing_docs are checked in repo."""
    if not isinstance(plan, dict):
        return [_problem("The plan is not usable", "it is not a JSON object")]
    problems = _unknown_keys("The plan", plan, PLAN_KEYS)
    if not _text(plan.get("kit")) or plan["kit"] not in paths.kits():
        problems.append(_problem("No kit named %s" % (plan.get("kit"),),
                                 "kits here: %s" % ", ".join(paths.kits())))
    else:
        problems += _kit_problems(plan)
    if "checks" in plan and not isinstance(plan["checks"], list):
        problems.append(_problem('"checks" is not a list', "the plan gives %r" % (plan["checks"],)))
    if not _text(plan.get("name")):
        problems.append(_problem("The plan has no name", '"name" must be a non-empty string'))
    if "purpose" in plan and not isinstance(plan["purpose"], str):
        problems.append(_problem("The plan's purpose is not text", "it is %r" % (plan["purpose"],)))
    problems += _stage_problems(plan.get("stages"))
    protected, protected_problems = _text_list(plan, "protected")
    problems += protected_problems
    for number, entry in enumerate(protected, 1):
        if not paths.is_relative_path(entry):
            problems.append(_problem('Entry %d of "protected" is not a relative path' % number,
                                     '%r must name a folder in the workspace, with no empty or ".." part'
                                     % (entry,)))
    answers = plan.get("answers", [])
    if not isinstance(answers, list):
        problems.append(_problem('"answers" is not a list', "the plan gives %r" % (answers,)))
    else:
        for number, item in enumerate(answers, 1):
            problems += _entry_problems("Answer %d" % number, item, ANSWER_KEYS)
    docs, doc_problems = _text_list(plan, "existing_docs")
    problems += doc_problems
    for doc in docs:
        if os.path.isabs(doc) or not os.path.exists(_join(repo, doc)):
            problems.append(_problem("The doc path %s does not exist" % doc,
                                     "existing_docs holds paths relative to the repository"))
    return problems


def read_plan(path, repo):
    # type: (str, str) -> tuple
    """(the plan or None, its problems)."""
    try:
        with open(path, encoding="utf-8") as handle:
            plan = json.load(handle)
    except (OSError, UnicodeDecodeError, ValueError) as error:
        return None, [_problem("The plan file was not read", "%s: %s" % (type(error).__name__, error))]
    return plan, validate_plan(plan, repo)
