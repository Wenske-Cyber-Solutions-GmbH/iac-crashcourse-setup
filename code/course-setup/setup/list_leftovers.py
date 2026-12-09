#!/usr/bin/env python3
"""Lists resources left in the participant groups, from `az resource list` JSON files."""

import json
import os
import sys

IGNORED_TYPES = frozenset(
    {
        "microsoft.consumption/budgets",
        "microsoft.authorization/roleassignments",
    }
)


def load_resources(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        raise ValueError("expected a JSON list of resources")
    return data


def is_ignored(resource):
    resource_type = resource.get("type") if isinstance(resource, dict) else None
    return isinstance(resource_type, str) and resource_type.lower() in IGNORED_TYPES


def find_leftovers(paths):
    """Return {group: [resources]} for groups that still hold resources."""
    leftovers = {}
    for path in paths:
        group = os.path.splitext(os.path.basename(path))[0]
        remaining = [r for r in load_resources(path) if not is_ignored(r)]
        if remaining:
            leftovers[group] = remaining
    return leftovers


def main(argv):
    if not argv:
        print("usage: list_leftovers.py <group>.json [<group>.json ...]", file=sys.stderr)
        return 2
    try:
        leftovers = find_leftovers(argv)
    except (OSError, ValueError) as err:  # json.JSONDecodeError is a ValueError
        print(f"ERROR: cannot read input: {err}", file=sys.stderr)
        return 2
    if not leftovers:
        print("OK: no leftovers in %d group(s)." % len(argv))
        return 0
    for group, resources in sorted(leftovers.items()):
        print(f"{group}: {len(resources)} leftover(s)")
        for r in resources:
            name = r.get("name", "?") if isinstance(r, dict) else "?"
            rtype = r.get("type", "?") if isinstance(r, dict) else "?"
            print(f"  {rtype}  {name}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
