#!/usr/bin/env python3
"""Prints a run command result and exits 0 only if it succeeded with exit code 0."""
import json
import sys


def main():
    try:
        view = json.loads(sys.stdin.read())
    except ValueError:
        print("ERROR: could not read the run command's result.", file=sys.stderr)
        return 1
    if not isinstance(view, dict):
        print("ERROR: unexpected run command result.", file=sys.stderr)
        return 1
    state = view.get("executionState")
    code = view.get("exitCode")
    print(f"run command state: {state}, exit code: {code}")
    error = view.get("error") or ""
    if error.strip():
        print("--- error (last 4 KB)")
        print(error.rstrip("\n"))
    print("--- output (last 4 KB)")
    print((view.get("output") or "").rstrip("\n"))
    sys.stdout.flush()
    if state == "Succeeded" and type(code) is int and code == 0:
        return 0
    print(f"ERROR: the script on the VM did not succeed (state {state}, exit code {code}).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
