"""Reads setup/course.env; a variable already set in the environment wins."""
import os
import re
from pathlib import Path

LINE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$")
# One top-level GitLab group path; also safe inside a Ruby or YAML string.
GROUP_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
GROUPS = ("COURSE_GROUP", "COURSE_INTERNAL_GROUP", "TEMPLATE_GROUP")


class SettingError(Exception):
    pass


def _file_values():
    path = Path(os.environ.get("COURSE_ENV") or Path(__file__).resolve().parent / "course.env")
    if not path.is_file():
        return {}
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = LINE_RE.match(line)
        if match:
            value = match.group(2)
            if len(value) >= 2 and value[0] == value[-1] == '"':
                value = value[1:-1]
            values[match.group(1)] = value
    return values


def setting(name):
    value = os.environ.get(name) or _file_values().get(name)
    if not value:
        raise SettingError(f"{name} is not set (setup/course.env, see course.env.example)")
    return value


def group(name):
    if name not in GROUPS:
        raise SettingError(f"unknown group setting {name}")
    value = setting(name)
    if not GROUP_RE.fullmatch(value):
        raise SettingError(f"{name} must be one top-level group path, got {value!r}")
    return value
