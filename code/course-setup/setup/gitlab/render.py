#!/usr/bin/env python3
"""Render the server-side Ruby scripts for the course GitLab setup.

    render.py projects --participants 00,01 --out <file> [--protect-main]
    render.py accounts --participants-file <csv> --out <file> [--only 00,01] [--reset] [--expires YYYY-MM-DD]
    render.py remove-accounts --participants-file <csv> --out <file> [--only 00,01]
    render.py runners --plan-id <id> --apply-id <id> --out <file>
"""
import argparse
import csv
import datetime
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
import course_env  # noqa: E402

NUMBER_RE = re.compile(r"^[0-9]{2}$")
EMAIL_RE = re.compile(r"^[^@\s'\"\\#<>]+@[^@\s'\"\\#<>]+\.[^@\s'\"\\#<>]+$")
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
# The run-command output keeps only its last 4 KB; this many one-time passwords fit.
MAX_PASSWORD_BATCH = 5


class RenderError(Exception):
    pass


def parse_numbers(value):
    numbers = value.split(",")
    for number in numbers:
        if not NUMBER_RE.match(number):
            raise RenderError(f"invalid participant number {number!r} (expected two digits)")
    if len(set(numbers)) != len(numbers):
        raise RenderError("participant numbers must be unique")
    return numbers


def parse_expiry(value):
    """A calendar date YYYY-MM-DD after today."""
    if not DATE_RE.fullmatch(value):
        raise RenderError(f"invalid --expires {value!r} (expected YYYY-MM-DD)")
    try:
        date = datetime.date.fromisoformat(value)
    except ValueError:
        raise RenderError(f"invalid --expires {value!r} (not a calendar date)") from None
    if date <= datetime.date.today():
        raise RenderError("--expires must be after today (for example the day after the course)")
    return date.isoformat()


def parse_runner_id(value):
    if not re.fullmatch(r"[1-9][0-9]{0,11}", value):
        raise RenderError(f"invalid runner id {value!r} (expected a positive integer)")
    return value


def ruby_str(value):
    """Single-quoted Ruby literal: no interpolation, only \\ and ' are special."""
    if CONTROL_RE.search(value):
        raise RenderError("control characters are not allowed in values")
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def read_participants(path):
    rows = []
    with open(path, newline="", encoding="utf-8") as handle:
        for index, row in enumerate(csv.reader(handle)):
            if not row or all(not cell.strip() for cell in row):
                continue
            row = [cell.strip() for cell in row]
            if index == 0 and [cell.lower() for cell in row] == ["nn", "name", "email"]:
                continue
            if len(row) != 3:
                raise RenderError(f"line {index + 1}: expected nn,name,email")
            nn, name, email = row
            if not NUMBER_RE.match(nn):
                raise RenderError(f"line {index + 1}: invalid participant number")
            if not name or CONTROL_RE.search(name):
                raise RenderError(f"line {index + 1}: invalid name")
            if not EMAIL_RE.match(email):
                raise RenderError(f"line {index + 1}: invalid e-mail address")
            rows.append((nn, name, email))
    if not rows:
        raise RenderError("no participants found")
    numbers = [row[0] for row in rows]
    if len(set(numbers)) != len(numbers):
        raise RenderError("participant numbers must be unique")
    return rows


def render_template(name, replacements):
    text = (HERE / name).read_text(encoding="utf-8")
    for key, value in replacements.items():
        if key not in text:
            raise RenderError(f"placeholder {key} missing in {name}")
        text = text.replace(key, value)
    return text


def groups(*names):
    return {f"__{name}__": ruby_str(course_env.group(name)) for name in names}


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
    sub = parser.add_subparsers(dest="command", required=True)
    projects = sub.add_parser("projects")
    projects.add_argument("--participants", required=True, help="comma-separated two-digit numbers")
    projects.add_argument("--out", required=True)
    projects.add_argument("--protect-main", action="store_true", help="also protect main (push: no one, merge: Maintainers)")
    accounts = sub.add_parser("accounts")
    accounts.add_argument("--participants-file", required=True, help="CSV nn,name,email (outside Git)")
    accounts.add_argument("--out", required=True)
    accounts.add_argument("--only", help="comma-separated numbers; render only these participants")
    accounts.add_argument("--reset", action="store_true", help="new one-time password for existing course accounts (needs --only)")
    accounts.add_argument("--expires", help="YYYY-MM-DD after today: expiry date of every course membership")
    remove = sub.add_parser("remove-accounts")
    remove.add_argument("--participants-file", required=True, help="CSV nn,name,email (outside Git)")
    remove.add_argument("--out", required=True)
    remove.add_argument("--only", help="comma-separated numbers; render only these participants")
    runners = sub.add_parser("runners")
    runners.add_argument("--plan-id", required=True, help="id of the config.toml entry plan")
    runners.add_argument("--apply-id", required=True, help="id of the config.toml entry apply")
    runners.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "runners":
            plan_id, apply_id = parse_runner_id(args.plan_id), parse_runner_id(args.apply_id)
            if plan_id == apply_id:
                raise RenderError("plan and apply runner ids must differ")
            text = render_template("course_runners.rb.tmpl",
                                   {"__PLAN_ID__": plan_id, "__APPLY_ID__": apply_id,
                                    **groups("COURSE_GROUP", "TEMPLATE_GROUP")})
        elif args.command == "projects":
            numbers = parse_numbers(args.participants)
            text = render_template(
                "course_projects.rb.tmpl",
                {
                    "__PARTICIPANTS__": "[" + ", ".join(ruby_str(n) for n in numbers) + "]",
                    "__PROTECT_MAIN__": "true" if args.protect_main else "false",
                    **groups("COURSE_GROUP", "COURSE_INTERNAL_GROUP", "TEMPLATE_GROUP"),
                },
            )
        else:
            rows = read_participants(args.participants_file)
            if getattr(args, "reset", False) and not args.only:
                raise RenderError("--reset needs --only with the participants to reset")
            if args.only:
                wanted = parse_numbers(args.only)
                missing = set(wanted) - {row[0] for row in rows}
                if missing:
                    raise RenderError(f"not in the CSV: {', '.join(sorted(missing))}")
                rows = [row for row in rows if row[0] in wanted]
            if args.command == "accounts" and len(rows) > MAX_PASSWORD_BATCH:
                raise RenderError(
                    f"at most {MAX_PASSWORD_BATCH} participants per run (use --only): "
                    "the run-command output keeps only its last 4 KB"
                )
            literal = "[" + ", ".join("[" + ", ".join(ruby_str(c) for c in row) + "]" for row in rows) + "]"
            if args.command == "accounts":
                expires = "nil" if args.expires is None else ruby_str(parse_expiry(args.expires))
                text = render_template(
                    "course_accounts.rb.tmpl",
                    {"__PARTICIPANTS__": literal, "__RESET__": "true" if getattr(args, "reset", False) else "false",
                     "__EXPIRES__": expires, **groups("COURSE_GROUP", "TEMPLATE_GROUP")},
                )
            else:
                text = render_template("remove_accounts.rb.tmpl", {"__PARTICIPANTS__": literal})
        write_output(args.out, text)
    except (RenderError, course_env.SettingError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
