#!/usr/bin/env python3
"""Check that one lab solution migrates into the next without destroying anything.

Usage:
    python3 checks/migration_check.py --from <solution dir> --to <solution dir>
        [--tofu PATH] [--var-file FILE]... [--var KEY=VALUE]...
"""

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

# Pinned tofu; the TOFU env var overrides it, --tofu wins over both.
DEFAULT_TOFU = os.environ.get("TOFU", str(Path.home() / ".local/opt/opentofu/1.13.10/tofu"))
RUN_TIMEOUT_SECONDS = 1800
MAX_OUTPUT_CHARS = 4000
COPY_IGNORE = shutil.ignore_patterns(
    ".terraform", "*.tfstate", "*.tfstate.backup", "tfplan", "tests"
)
# Lab backend blocks have no nested braces.
BACKEND_BLOCK = re.compile(r'[ \t]*backend\s+"[^"]+"\s*\{[^{}]*\}[ \t]*\n?')
STATE_FILE = "terraform.tfstate"
PLAN_FILE = "tfplan"
EXIT_TIMEOUT = 124
GROUP_VARIABLE = "resource_group_name"


def subprocess_runner(argv, cwd):
    """Run an argument list without a shell; return (code, stdout, stderr)."""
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
        return 127, "", "executable not found: %s" % argv[0]
    except subprocess.TimeoutExpired:
        return 124, "", "timeout after %d s" % RUN_TIMEOUT_SECONDS
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def strip_backend(text):
    """Remove `backend "<type>" { ... }` blocks so the state stays local."""
    return BACKEND_BLOCK.sub("", text)


def prepare_copy(source, destination):
    """Copy a solution without state, plugins and tests; drop its backend."""
    shutil.copytree(source, destination, ignore=COPY_IGNORE)
    for tf_file in Path(destination).rglob("*.tf"):
        original = tf_file.read_text(encoding="utf-8")
        stripped = strip_backend(original)
        if stripped != original:
            tf_file.write_text(stripped, encoding="utf-8")


def _change_actions(change):
    try:
        address = change["address"]
        actions = change["change"]["actions"]
    except (KeyError, TypeError):
        raise ValueError("malformed resource_changes entry: %r" % (change,))
    if not isinstance(actions, list):
        raise ValueError("malformed actions for %s" % address)
    return address, actions


def _resource_changes(plan):
    if not isinstance(plan, dict) or "format_version" not in plan:
        raise ValueError("not a tofu plan JSON (format_version missing)")
    changes = plan.get("resource_changes", [])
    if not isinstance(changes, list):
        raise ValueError("resource_changes is not a list")
    return changes


def find_destroying_changes(plan):
    """Addresses whose actions contain delete (replace = delete + create)."""
    destroying = []
    for change in _resource_changes(plan):
        address, actions = _change_actions(change)
        if "delete" in actions:
            destroying.append(address)
    return destroying


def summarize(plan):
    """Counts per action plus the number of moved addresses."""
    counts = Counter({"create": 0, "update": 0, "delete": 0, "moved": 0})
    for change in _resource_changes(plan):
        _address, actions = _change_actions(change)
        for action in ("create", "update", "delete"):
            if action in actions:
                counts[action] += 1
        if change.get("previous_address"):
            counts["moved"] += 1
    return dict(counts)


def _tail(text):
    return text[-MAX_OUTPUT_CHARS:]


class Failure(Exception):
    """A tofu step failed; carries the step name, exit code and its output."""

    def __init__(self, name, code=None):
        super().__init__(name)
        self.code = code


def _step(runner, argv, cwd, name, stderr):
    try:
        code, out, err = runner(argv, cwd)
    except OSError as exc:
        print("[%s] could not run: %s" % (name, exc), file=stderr)
        raise Failure(name)
    if code != 0:
        print(
            "[%s] failed (exit %s):\n%s" % (name, code, _tail(out + err)),
            file=stderr,
        )
        raise Failure(name, code)
    return out


def _group_hint(var_args):
    prefix = "-var=%s=" % GROUP_VARIABLE
    for arg in reversed(var_args):
        if arg.startswith(prefix):
            return "variable %s = %s" % (GROUP_VARIABLE, arg[len(prefix):])
    return "variable %s (from your var files)" % GROUP_VARIABLE


def _print_orphan_hint(stderr, var_args):
    """A killed tofu cannot save its last state: resources may be orphaned."""
    print(
        "HINT: tofu was killed or interrupted during apply or destroy and "
        "may not have saved its last state, so a resource can exist in Azure "
        "without being in the state. Check the participant group (%s) with "
        "setup/list_leftovers.py." % _group_hint(var_args),
        file=stderr,
    )


class _Terminated(KeyboardInterrupt):
    """Raised by the SIGTERM/SIGHUP handlers so `finally` runs the destroy."""


def _raise_terminated(signum, _frame):
    raise _Terminated("terminated by signal %d" % signum)


def _install_signal_handlers():
    """Route SIGTERM and SIGHUP to an exception; return the old handlers."""
    previous = {}
    for name in ("SIGTERM", "SIGHUP"):
        signum = getattr(signal, name, None)
        if signum is None:
            continue
        try:
            previous[signum] = signal.signal(signum, _raise_terminated)
        except ValueError:  # not the main thread
            pass
    return previous


def _restore_signal_handlers(previous):
    for signum, handler in previous.items():
        signal.signal(signum, handler)


def run_check(
    source_from, source_to, tofu, var_args, runner, stdout, stderr
):
    workdir = Path(tempfile.mkdtemp(prefix="migration-check-"))
    print(
        "workdir: %s\nThe local state lives there until the run ends; if the "
        "run is killed, see the trainer note in the README." % workdir,
        file=stderr,
    )
    from_dir = workdir / "from"
    to_dir = workdir / "to"
    common = ["-input=false", "-no-color"]

    result = 3
    apply_attempted = False
    orphan_hint = False
    try:
        try:
            prepare_copy(source_from, from_dir)
            prepare_copy(source_to, to_dir)
            _step(runner, [tofu, "init"] + common, from_dir, "init from", stderr)
            apply_attempted = True
            try:
                _step(
                    runner,
                    [tofu, "apply", "-auto-approve"] + common + var_args,
                    from_dir,
                    "apply from",
                    stderr,
                )
            except Failure as exc:
                orphan_hint = exc.code == EXIT_TIMEOUT
                raise
            except KeyboardInterrupt:
                orphan_hint = True
                raise
            shutil.copy2(from_dir / STATE_FILE, to_dir / STATE_FILE)
            _step(runner, [tofu, "init"] + common, to_dir, "init to", stderr)
            _step(
                runner,
                [tofu, "plan", "-out=" + PLAN_FILE] + common + var_args,
                to_dir,
                "plan to",
                stderr,
            )
            shown = _step(
                runner,
                [tofu, "show", "-json", "-no-color", PLAN_FILE],
                to_dir,
                "show plan",
                stderr,
            )
            try:
                plan = json.loads(shown)
                destroying = find_destroying_changes(plan)
                summary = summarize(plan)
            except (ValueError, AttributeError) as exc:
                print("[show plan] unusable plan JSON: %s" % exc, file=stderr)
                raise Failure("parse plan")
            print(
                "plan summary: %(moved)d moved, %(create)d create, "
                "%(update)d update, %(delete)d delete" % summary,
                file=stdout,
            )
            if destroying:
                print("FAIL: the plan would delete or replace:", file=stdout)
                for address in destroying:
                    print("  - %s" % address, file=stdout)
                result = 1
            else:
                print("PASS: no resource is deleted or replaced.", file=stdout)
                result = 0
        except Failure:
            result = 3
        except OSError as exc:
            print("error: %s" % exc, file=stderr)
            result = 3
        except KeyboardInterrupt:
            print("interrupted: cleaning up", file=stderr)
            result = 3
    finally:
        leftovers = False
        if apply_attempted:
            try:
                _step(
                    runner,
                    [tofu, "destroy", "-auto-approve"] + common + var_args,
                    from_dir,
                    "destroy from",
                    stderr,
                )
            except Failure as exc:
                leftovers = True
                orphan_hint = orphan_hint or exc.code == EXIT_TIMEOUT
            except KeyboardInterrupt:
                leftovers = True
                orphan_hint = True
        if orphan_hint:
            _print_orphan_hint(stderr, var_args)
        if leftovers:
            print(
                "LEFTOVERS: destroy failed, resources may remain in Azure.\n"
                "State and configuration are kept in %s\n"
                "Re-run `tofu destroy` there with the same variables, then "
                "check the participant group with setup/list_leftovers.py."
                % from_dir,
                file=stderr,
            )
            result = 3
        else:
            shutil.rmtree(workdir, ignore_errors=True)
    return result


def _parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--from", dest="source_from", required=True, metavar="DIR")
    parser.add_argument("--to", dest="source_to", required=True, metavar="DIR")
    parser.add_argument("--tofu", default=DEFAULT_TOFU)
    parser.add_argument(
        "--var-file", action="append", default=[], metavar="FILE",
        help="passed to apply, plan and destroy; may be repeated",
    )
    parser.add_argument(
        "--var", action="append", default=[], metavar="KEY=VALUE",
        help="passed to apply, plan and destroy; may be repeated",
    )
    return parser.parse_args(argv)


def main(argv=None, runner=subprocess_runner, stdout=None, stderr=None):
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    try:
        args = _parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0

    for label, path in (("--from", args.source_from), ("--to", args.source_to)):
        if not Path(path).is_dir():
            print("error: %s is not a directory: %s" % (label, path), file=stderr)
            return 2

    var_args = []
    for var_file in args.var_file:
        resolved = Path(var_file).resolve()
        if not resolved.is_file():
            print("error: --var-file not found: %s" % var_file, file=stderr)
            return 2
        var_args.append("-var-file=%s" % resolved)
    for assignment in args.var:
        if "=" not in assignment or assignment.startswith("="):
            print("error: --var needs KEY=VALUE: %r" % assignment, file=stderr)
            return 2
        var_args.append("-var=%s" % assignment)

    previous_handlers = _install_signal_handlers()
    try:
        return run_check(
            Path(args.source_from).resolve(),
            Path(args.source_to).resolve(),
            args.tofu,
            var_args,
            runner,
            stdout,
            stderr,
        )
    finally:
        _restore_signal_handlers(previous_handlers)


if __name__ == "__main__":
    sys.exit(main())
