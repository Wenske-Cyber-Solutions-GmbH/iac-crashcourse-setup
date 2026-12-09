#!/usr/bin/env python3
"""Render the server-side load-test script from load_test.rb.tmpl.

    render_load_test.py --mode open|report|cleanup --out <file> [--count N | --participants 01,02]
"""
import argparse
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
sys.path.insert(0, str(REPO_ROOT / "setup"))
import course_env  # noqa: E402

NUMBER_RE = re.compile(r"[0-9]{2}")
MODES = ("open", "report", "cleanup")
DEFAULT_COUNT = 12
MAX_COUNT = 99


class RenderError(Exception):
    pass


def participants_from_count(count):
    if not 1 <= count <= MAX_COUNT:
        raise RenderError(f"count must be between 1 and {MAX_COUNT}")
    return [f"{n:02d}" for n in range(1, count + 1)]


def parse_numbers(value):
    numbers = value.split(",")
    for number in numbers:
        if not NUMBER_RE.fullmatch(number):
            raise RenderError(f"invalid participant number {number!r} (expected two digits)")
    if len(set(numbers)) != len(numbers):
        raise RenderError("participant numbers must be unique")
    return numbers


def render(mode, numbers):
    if mode not in MODES:
        raise RenderError(f"unknown mode {mode!r}")
    text = (HERE / "load_test.rb.tmpl").read_text(encoding="utf-8")
    literal = "[" + ", ".join(f"'{n}'" for n in numbers) + "]"
    group = f"'{course_env.group('COURSE_GROUP')}'"
    for key, value in (("__PARTICIPANTS__", literal), ("__MODE__", f"'{mode}'"), ("__COURSE_GROUP__", group)):
        if key not in text:
            raise RenderError(f"placeholder {key} missing in template")
        text = text.replace(key, value)
    return text


def write_output(out, text):
    target = Path(out).resolve()
    if target == REPO_ROOT or REPO_ROOT in target.parents:
        raise RenderError("refusing to write inside the repository; choose a temporary directory")
    if not target.parent.is_dir():
        raise RenderError(f"directory {target.parent} does not exist")
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(target, 0o600)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", required=True, choices=MODES)
    parser.add_argument("--out", required=True)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--count", type=int, default=None, help=f"participants 01..N (default {DEFAULT_COUNT})")
    group.add_argument("--participants", help="comma-separated two-digit numbers")
    args = parser.parse_args(argv)
    try:
        if args.participants:
            numbers = parse_numbers(args.participants)
        else:
            numbers = participants_from_count(args.count if args.count is not None else DEFAULT_COUNT)
        write_output(args.out, render(args.mode, numbers))
    except (RenderError, course_env.SettingError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
