#!/usr/bin/env python3
"""Evaluate the pipelines of the Lab 6 load test.

    load_report.py <pipelines.json> [--limit 600] [--expect N]
"""
import argparse
import json
import sys
from datetime import datetime, timezone

LIMIT_SECONDS = 600
DONE_OK = {"success", "manual"}
DONE_BAD = {"failed", "canceled", "cancelled", "skipped"}


class InputError(Exception):
    pass


def parse_time(value):
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        return datetime.fromtimestamp(value, timezone.utc)
    if not isinstance(value, str):
        raise InputError(f"invalid timestamp {value!r}")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise InputError(f"invalid timestamp {value!r}") from error


def load_pipelines(text):
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = None
        for line in reversed(text.splitlines()):
            line = line.strip()
            if line.startswith("["):
                try:
                    data = json.loads(line)
                    break
                except json.JSONDecodeError:
                    continue
        if data is None:
            raise InputError("no JSON list of pipelines found")
    if isinstance(data, dict) and "pipelines" in data:
        data = data["pipelines"]
    if not isinstance(data, list) or not data:
        raise InputError("expected a non-empty list of pipelines")
    for item in data:
        if not isinstance(item, dict) or "status" not in item:
            raise InputError("every pipeline needs at least a status")
    return data


def evaluate(pipelines, limit=LIMIT_SECONDS, expect=None):
    """Return (rows, problems). A row is a dict; problems is a list of strings."""
    rows = []
    problems = []
    for item in pipelines:
        label = f"{item.get('nn', '?')}#{item.get('id', '?')}"
        status = str(item["status"])
        created = parse_time(item.get("created_at"))
        started = parse_time(item.get("started_at"))
        finished = parse_time(item.get("finished_at"))
        row = {"label": label, "status": status, "queue": None, "run": None, "total": None}
        if status in DONE_BAD:
            problems.append(f"{label}: status {status}")
        elif status not in DONE_OK:
            problems.append(f"{label}: not finished (status {status})")
        if created and started:
            row["queue"] = (started - created).total_seconds()
        if started and finished:
            row["run"] = (finished - started).total_seconds()
        if created and finished:
            row["total"] = (finished - created).total_seconds()
        elif status in DONE_OK:
            problems.append(f"{label}: timestamps missing, total unknown")
        if row["total"] is not None and row["total"] > limit:
            problems.append(f"{label}: total {row['total']:.0f} s exceeds {limit} s")
        rows.append(row)
    if expect is not None:
        seen = {str(item.get("nn")) for item in pipelines if item.get("nn") is not None}
        if len(seen) < expect:
            problems.append(f"only {len(seen)} of {expect} participants have a pipeline")
    return rows, problems


def fmt(seconds):
    return "-" if seconds is None else f"{seconds:.0f}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pipelines_json")
    parser.add_argument("--limit", type=int, default=LIMIT_SECONDS, help="seconds (default 600)")
    parser.add_argument("--expect", type=int, help="expected number of participants with a pipeline")
    args = parser.parse_args(argv)
    try:
        with open(args.pipelines_json, encoding="utf-8") as handle:
            pipelines = load_pipelines(handle.read())
        rows, problems = evaluate(pipelines, args.limit, args.expect)
    except (OSError, InputError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    print(f"{'pipeline':<14}{'status':<12}{'queue s':>9}{'run s':>9}{'total s':>9}")
    for row in rows:
        print(f"{row['label']:<14}{row['status']:<12}{fmt(row['queue']):>9}{fmt(row['run']):>9}{fmt(row['total']):>9}")
    timed = [row for row in rows if row["total"] is not None]
    if timed:
        slowest = max(timed, key=lambda row: row["total"])
        print(f"slowest: {slowest['label']} total {slowest['total']:.0f} s (limit {args.limit} s)")
    print(f"pipelines: {len(rows)}")
    if problems:
        print("RESULT: FAIL")
        for problem in problems:
            print(f"  {problem}")
        return 1
    print("RESULT: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
