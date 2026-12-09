#!/usr/bin/env python3
"""Check every lab of the course: fmt, init, validate, test, tflint, Checkov.

Usage:
    python3 checks/check_labs.py [--lab [GROUP/]NN] [--tofu PATH] [--tflint PATH]
"""

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPOS_DIR = Path(__file__).resolve().parents[2]
# Pinned tools; TOFU/TFLINT env vars override them, --tofu/--tflint win over both.
DEFAULT_TOFU = os.environ.get("TOFU", str(Path.home() / ".local/opt/opentofu/1.13.10/tofu"))
DEFAULT_TFLINT = os.environ.get("TFLINT", str(Path.home() / ".local/opt/tflint/0.66.0/tflint"))
DEFAULT_CHECKOV = "/opt/homebrew/bin/checkov"
DEFAULT_TFLINT_CONFIG = REPOS_DIR / "azure-infra" / ".tflint.hcl"
DEFAULT_CHECKOV_CONFIG = REPOS_DIR / "azure-infra" / ".checkov.yaml"
DEFAULT_LABS_ROOT = REPOS_DIR.parent / "exercises"
DEFAULT_RESULTS = Path(__file__).resolve().parent / "results.json"

LAB_GROUPS = ("basics", "extra")
LAB_DIR = re.compile(r"^[0-9]{2}-")
LAB_FILTER = re.compile(r"(?:(basics|extra)/)?([0-9]{2})")
FOLDER_KINDS = ("start", "solution")
COLUMNS = ("fmt", "validate", "test", "tflint", "checkov")
# Steps that report into a table column.
STEP_COLUMN = {
    "fmt": "fmt",
    "init": "validate",
    "validate": "validate",
    "test": "test",
    "tflint": "tflint",
    "checkov": "checkov",
}
RUN_TIMEOUT_SECONDS = 600
MAX_OUTPUT_CHARS = 4000


@dataclass(frozen=True)
class Tools:
    tofu: str
    tflint: str
    tflint_config: str
    checkov: str
    checkov_config: str


@dataclass(frozen=True)
class Folder:
    kind: str
    path: Path


@dataclass(frozen=True)
class Lab:
    name: str
    folders: tuple


@dataclass(frozen=True)
class Command:
    step: str
    argv: list


def _has_tf_files(folder):
    return any(
        ".terraform" not in p.parts for p in folder.rglob("*.tf")
    )


def _matches(group, lab_dir, only):
    """`only` is "NN" (any group) or "group/NN"; None selects every lab."""
    if only is None:
        return True
    match = LAB_FILTER.fullmatch(only)
    if match is None:
        raise ValueError("lab filter must be NN or GROUP/NN: %r" % only)
    wanted_group, number = match.groups()
    if wanted_group is not None and wanted_group != group:
        return False
    return lab_dir.name.startswith(number + "-")


def discover_labs(root, only=None):
    """Return "group/NN-name" labs whose start or solution folder has .tf files."""
    labs = []
    for group in LAB_GROUPS:
        group_dir = root / group
        if not group_dir.is_dir():
            continue
        for lab_dir in sorted(group_dir.iterdir()):
            if not lab_dir.is_dir() or not LAB_DIR.match(lab_dir.name):
                continue
            if not _matches(group, lab_dir, only):
                continue
            folders = tuple(
                Folder(kind, lab_dir / kind)
                for kind in FOLDER_KINDS
                if (lab_dir / kind).is_dir() and _has_tf_files(lab_dir / kind)
            )
            if folders:
                labs.append(Lab("%s/%s" % (group, lab_dir.name), folders))
    return labs


def build_commands(kind, tools):
    """Commands for one folder, run with the folder as working directory."""
    if kind not in FOLDER_KINDS:
        raise ValueError("unknown folder kind: %r" % kind)
    commands = [
        Command("fmt", [tools.tofu, "fmt", "-check", "-recursive"]),
        Command("init", [tools.tofu, "init", "-backend=false"]),
        Command("validate", [tools.tofu, "validate"]),
    ]
    if kind == "solution":
        commands += [
            Command("test", [tools.tofu, "test"]),
            Command("tflint", [tools.tflint, "--config", tools.tflint_config]),
            Command(
                "checkov",
                [tools.checkov, "-d", ".", "--config-file", tools.checkov_config],
            ),
        ]
    return commands


def subprocess_runner(argv, cwd):
    """Run an argument list without a shell; return (returncode, combined output)."""
    try:
        proc = subprocess.run(
            argv,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=RUN_TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError:
        return 127, "executable not found: %s" % argv[0]
    except subprocess.TimeoutExpired:
        return 124, "timeout after %d s" % RUN_TIMEOUT_SECONDS
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def load_results(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError("%s: expected a JSON object" % path)
    return data


def sandbox_date(results, lab):
    entry = results.get(lab)
    if isinstance(entry, dict) and entry.get("apply_destroy"):
        return str(entry["apply_destroy"])
    return "never"


def check_folder(lab, folder, tools, runner, stderr):
    """Run all commands of one folder; return {column: status}."""
    statuses = {}
    init_failed = False
    for command in build_commands(folder.kind, tools):
        column = STEP_COLUMN[command.step]
        if init_failed and command.step in ("validate", "test"):
            statuses[column] = "FAIL" if column == "validate" else "skip"
            continue
        code, output = runner(command.argv, folder.path)
        if code == 0:
            statuses.setdefault(column, "ok")
            continue
        statuses[column] = "FAIL"
        if command.step == "init":
            init_failed = True
        print(
            "[%s/%s] %s failed (exit %s):\n%s"
            % (lab, folder.kind, command.step, code, output[-MAX_OUTPUT_CHARS:]),
            file=stderr,
        )
    return statuses


def merge_statuses(per_folder):
    """FAIL beats skip beats ok beats '-' (step not run in any folder)."""
    merged = {}
    for column in COLUMNS:
        values = [s[column] for s in per_folder if column in s]
        if "FAIL" in values:
            merged[column] = "FAIL"
        elif "skip" in values:
            merged[column] = "skip"
        elif values:
            merged[column] = "ok"
        else:
            merged[column] = "-"
    return merged


def format_table(rows):
    header = ("lab",) + COLUMNS + ("sandbox",)
    table = [header] + rows
    widths = [max(len(row[i]) for row in table) for i in range(len(header))]
    return "\n".join(
        " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip()
        for row in table
    )


def main(argv=None, runner=subprocess_runner, stdout=None, stderr=None):
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--lab", metavar="[GROUP/]NN",
        help="check only lab NN, e.g. 02 (both groups) or basics/02",
    )
    parser.add_argument("--tofu", default=DEFAULT_TOFU)
    parser.add_argument("--tflint", default=DEFAULT_TFLINT)
    parser.add_argument("--tflint-config", default=str(DEFAULT_TFLINT_CONFIG))
    parser.add_argument("--checkov", default=DEFAULT_CHECKOV)
    parser.add_argument("--checkov-config", default=str(DEFAULT_CHECKOV_CONFIG))
    parser.add_argument("--labs-root", default=str(DEFAULT_LABS_ROOT))
    parser.add_argument("--results", default=str(DEFAULT_RESULTS))
    args = parser.parse_args(argv)

    if args.lab is not None and not LAB_FILTER.fullmatch(args.lab):
        print("error: --lab must be NN or GROUP/NN, e.g. 01 or basics/01", file=stderr)
        return 2

    tools = Tools(
        tofu=args.tofu,
        tflint=args.tflint,
        tflint_config=str(Path(args.tflint_config).resolve()),
        checkov=args.checkov,
        checkov_config=str(Path(args.checkov_config).resolve()),
    )
    labs = discover_labs(Path(args.labs_root), only=args.lab)
    if not labs:
        print("error: no labs found in %s" % args.labs_root, file=stderr)
        return 2

    results = load_results(Path(args.results))
    rows = []
    failed = False
    for lab in labs:
        per_folder = [
            check_folder(lab.name, folder, tools, runner, stderr)
            for folder in lab.folders
        ]
        merged = merge_statuses(per_folder)
        if any(status in ("FAIL", "skip") for status in merged.values()):
            failed = True
        rows.append(
            (lab.name,)
            + tuple(merged[c] for c in COLUMNS)
            + (sandbox_date(results, lab.name),)
        )
    print(format_table(rows), file=stdout)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
