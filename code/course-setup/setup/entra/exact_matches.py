#!/usr/bin/env python3
"""Prints the users of a Graph response only if every one is an exact match, else nothing."""
import json
import re
import sys

ID_RE = re.compile(r"^[0-9A-Za-z-]+$")
CREATED_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+(Z|[+-][0-9]{2}:[0-9]{2})$")


def same(a, b):
    return isinstance(a, str) and isinstance(b, str) and a.casefold() == b.casefold()


def matches(kind, user, expected):
    if kind == "guest":
        return user.get("userType") == "Guest" and same(user.get("mail"), expected[0])
    if kind == "account":
        return (user.get("userType") == "Member" and same(user.get("userPrincipalName"), expected[0])
                and same(user.get("mailNickname"), expected[1]))
    raise ValueError(f"unknown kind {kind}")


def main(argv):
    usage = {"guest": 1, "account": 2}
    if len(argv) < 2 or argv[1] not in usage or len(argv) != 2 + usage[argv[1]]:
        print("usage: exact_matches.py guest <email> | account <upn> <mail-nickname>", file=sys.stderr)
        return 2
    kind, expected = argv[1], argv[2:]
    try:
        response = json.loads(sys.stdin.read())
    except ValueError:
        print("error: unreadable Graph response", file=sys.stderr)
        return 1
    if not isinstance(response, dict) or not isinstance(response.get("value"), list):
        print("error: unexpected Graph response", file=sys.stderr)
        return 1
    if "@odata.nextLink" in response:
        print("error: paged Graph response; refusing to continue", file=sys.stderr)
        return 1
    rows = []
    for user in response["value"]:
        if not isinstance(user, dict) or not matches(kind, user, expected):
            print(f"error: Graph returned a user that is not an exact {kind} match", file=sys.stderr)
            return 1
        object_id = user.get("id")
        if not isinstance(object_id, str) or not ID_RE.match(object_id):
            print("error: Graph returned an unexpected object id", file=sys.stderr)
            return 1
        created = user.get("createdDateTime")
        if created is None:
            created = "-"
        elif not isinstance(created, str) or not CREATED_RE.match(created):
            print("error: Graph returned an unexpected creation time", file=sys.stderr)
            return 1
        address = user.get("mail") if kind == "guest" else user.get("userPrincipalName")
        rows.append(f"{object_id}\t{created}\t{address}")
    for row in rows:
        print(row)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
