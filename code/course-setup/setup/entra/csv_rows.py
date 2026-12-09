#!/usr/bin/env python3
"""Checks participants.csv (nn,name,email) and prints nn<TAB>email<TAB>name per row."""
import csv
import re
import sys

NUMBER_RE = re.compile(r"^[0-9]{2}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def rows(path):
    result = []
    with open(path, newline="", encoding="utf-8") as handle:
        for index, row in enumerate(csv.reader(handle)):
            row = [cell.strip() for cell in row]
            if not any(row):
                continue
            if index == 0 and [cell.lower() for cell in row] == ["nn", "name", "email"]:
                continue
            if len(row) != 3:
                raise ValueError(f"line {index + 1}: expected nn,name,email")
            nn, name, email = row
            if not NUMBER_RE.match(nn):
                raise ValueError(f"line {index + 1}: invalid participant number")
            if not name or CONTROL_RE.search(name):
                raise ValueError(f"line {index + 1}: invalid name")
            if not EMAIL_RE.match(email):
                raise ValueError(f"line {index + 1}: invalid e-mail address")
            result.append((nn, email, name))
    if not result:
        raise ValueError("no participants found")
    if len({r[0] for r in result}) != len(result):
        raise ValueError("participant numbers must be unique")
    return result


def main(argv):
    if len(argv) != 2:
        print("usage: csv_rows.py <participants.csv>", file=sys.stderr)
        return 2
    try:
        for nn, email, name in rows(argv[1]):
            print(f"{nn}\t{email}\t{name}")
    except (ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
