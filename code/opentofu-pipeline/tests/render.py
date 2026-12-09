"""Renders a GitLab CI/CD component template like GitLab 17.1 does, for the tests."""
import json
import re
from pathlib import Path

import yaml

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
_INPUT_RE = re.compile(r"\$\[\[\s*inputs\.([A-Za-z0-9_]+)\s*\]\]")
_DOC_SPLIT_RE = re.compile(r"^---[ \t]*$", re.MULTILINE)


MR_IF = '$CI_PIPELINE_SOURCE == "merge_request_event"'
MAIN_IF = "$CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH"


def script(job):
    """before_script and script of a job as one string."""
    return "\n".join(job.get("before_script", []) + job["script"])


def all_lines(job):
    """Every script line of a job: before_script, script, after_script."""
    return job.get("before_script", []) + job["script"] + job.get("after_script", [])


def _read_documents(name):
    text = (TEMPLATES / f"{name}.yml").read_text(encoding="utf-8")
    parts = _DOC_SPLIT_RE.split(text, maxsplit=1)
    if len(parts) != 2:
        raise ValueError(f"templates/{name}.yml must contain a spec and a jobs document")
    return parts[0], parts[1]


def load_spec(name):
    """Return the `spec.inputs` mapping of templates/<name>.yml."""
    spec_text, _ = _read_documents(name)
    return yaml.safe_load(spec_text)["spec"]["inputs"]


_TYPES = {"string": str, "boolean": bool, "array": list, "number": (int, float)}


def _check(key, value, definition):
    expected = _TYPES[definition.get("type", "string")]
    if not isinstance(value, expected) or (expected is not bool and isinstance(value, bool)):
        raise TypeError(f"input '{key}': {value!r} is not of type {definition.get('type', 'string')}")
    if "options" in definition and value not in definition["options"]:
        raise ValueError(f"input '{key}': {value!r} not in {definition['options']}")
    if "regex" in definition and not re.fullmatch(definition["regex"], str(value)):
        raise ValueError(f"input '{key}': {value!r} does not match {definition['regex']}")


def _flatten(lines):
    flat = []
    for line in lines:
        flat.extend(_flatten(line) if isinstance(line, list) else [line])
    return flat


def render(name, **inputs):
    """Return the jobs document of templates/<name>.yml with inputs applied."""
    spec = load_spec(name)
    unknown = set(inputs) - set(spec)
    if unknown:
        raise KeyError(f"unknown inputs: {sorted(unknown)}")
    values = {}
    for key, definition in spec.items():
        definition = definition or {}
        if key in inputs:
            values[key] = inputs[key]
        elif "default" in definition:
            values[key] = definition["default"]
        else:
            raise KeyError(f"missing required input: {key}")
        _check(key, values[key], definition)

    def substitute(match):
        key = match.group(1)
        if key not in values:
            raise KeyError(f"template uses undeclared input: {key}")
        value = values[key]
        return json.dumps(value) if isinstance(value, (list, bool)) else str(value)

    _, jobs_text = _read_documents(name)
    document = yaml.safe_load(_INPUT_RE.sub(substitute, jobs_text))
    for job in document.values():
        if isinstance(job, dict):
            for section in ("before_script", "script", "after_script"):
                if section in job:
                    job[section] = _flatten(job[section])
    return document
