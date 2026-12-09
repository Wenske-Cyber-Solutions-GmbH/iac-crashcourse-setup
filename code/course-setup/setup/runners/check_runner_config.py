#!/usr/bin/env python3
"""Check config.toml on the plan VM and the apply VM: one runner each, with only its own identity.

    check_runner_config.py --plan <view.json> --apply <view.json> --ids <file>
"""
import argparse
import json
import posixpath
import re
import sys

ETC = "/etc/gitlab-runner"
AZURE = f"{ETC}/azure"
GUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
CERT_PATH = "/run/secrets/azure/client.pfx"
# Two ways a runner signs in: a service principal certificate mounted from its own folder, or the
# managed identity of its VM (nothing mounted).
CERTIFICATE = {"ARM_CLIENT_ID", "ARM_TENANT_ID", "ARM_CLIENT_CERTIFICATE_PATH"}
MANAGED = {"ARM_CLIENT_ID", "ARM_TENANT_ID", "ARM_USE_MSI"}
WITHHELD = "<withheld>"
# 13 merge request plans in exercise 6 at once; merges to main come in smaller waves.
MIN_CONCURRENT = {"plan": 4, "apply": 2}


def parse(view):
    """Returns (rows, concurrent, problems) from the run command's instance view."""
    if not isinstance(view, dict) or view.get("executionState") != "Succeeded" or view.get("exitCode") != 0:
        return [], None, ["the read-back did not succeed"]
    lines = str(view.get("output") or "").splitlines()
    begins = [line for line in lines if line.startswith("BEGIN runners=")]
    ends = [line for line in lines if line.startswith("END runners=")]
    if len(begins) != 1 or len(ends) != 1:
        return [], None, ["the read-back output is incomplete (cut off or repeated); nothing can be checked"]
    fields = dict(part.split("=", 1) for part in begins[0].split()[1:] if "=" in part)
    count = fields.get("runners")
    if ends[0] != f"END runners={count}":
        return [], None, ["BEGIN and END of the read-back do not match"]
    rows = []
    for line in lines:
        if line.startswith("RUNNER "):
            try:
                row = json.loads(line[len("RUNNER "):])
            except ValueError:
                return [], None, ["unreadable RUNNER line"]
            if not isinstance(row, dict):
                return [], None, ["unexpected RUNNER line"]
            rows.append(row)
    if str(len(rows)) != count:
        return [], None, ["the number of RUNNER lines does not match BEGIN"]
    concurrent = fields.get("concurrent", "")
    return rows, int(concurrent) if concurrent.isdigit() else None, []


def host_path(volume):
    """Normalised host side of a Docker volume, or None if it can't be judged."""
    if not isinstance(volume, str) or not volume or WITHHELD in volume:
        return None
    host = volume.split(":", 1)[0]
    if not host:
        return None
    if host.startswith("/"):
        # Collapse every run of slashes first: normpath keeps a leading "//".
        host = posixpath.normpath("/" + re.sub(r"/+", "/", host).lstrip("/"))
    return host


def reaches(host, folder):
    """True if a mount of host exposes folder or part of it."""
    return host == "/" or host == folder or host.startswith(folder + "/") or folder.startswith(host + "/")


def check_entry(role, row, problems):
    runner_id = row.get("id")
    if type(runner_id) is not int or runner_id <= 0:
        problems.append(f"{role}: id {runner_id!r} is not a positive integer")
    if row.get("executor") != "docker":
        problems.append(f"{role}: executor {row.get('executor')!r}, expected docker")
    if row.get("privileged") is not False:
        problems.append(f"{role}: privileged is {row.get('privileged')!r}, expected false")
    environment = row.get("environment")
    names = set(environment) if isinstance(environment, dict) else None
    if names == CERTIFICATE:
        expected = {f"{AZURE}/{role}:/run/secrets/azure:ro", "/cache"}
    elif names == MANAGED:
        expected = {"/cache"}
    else:
        shown = sorted(names) if names is not None else environment
        problems.append(f"{role}: environment names {shown!r}, expected {sorted(CERTIFICATE)!r} "
                        f"(certificate) or {sorted(MANAGED)!r} (managed identity)")
        return
    volumes = row.get("volumes")
    if not isinstance(volumes, list) or set(volumes) != expected or len(volumes) != len(expected):
        problems.append(f"{role}: volumes {volumes!r}, expected {sorted(expected)!r}")
    if names == CERTIFICATE and environment["ARM_CLIENT_CERTIFICATE_PATH"] != CERT_PATH:
        problems.append(f"{role}: ARM_CLIENT_CERTIFICATE_PATH={environment['ARM_CLIENT_CERTIFICATE_PATH']!r}, "
                        f"expected {CERT_PATH!r}")
    for key in ("ARM_CLIENT_ID", "ARM_TENANT_ID"):
        if not isinstance(environment[key], str) or not GUID_RE.fullmatch(environment[key]):
            problems.append(f"{role}: {key} is not a GUID")


def check_vm(role, rows, concurrent):
    """Returns (entry, problems) for the VM of one role."""
    problems = []
    own = f"{AZURE}/{role}"
    for row in rows:
        volumes = row.get("volumes")
        if volumes is None:
            volumes = []
        if not isinstance(volumes, list):
            problems.append(f"{role} VM: {row.get('name')!r} volumes {volumes!r} are not a list")
            continue
        for volume in volumes:
            host = host_path(volume)
            if host is None:
                problems.append(f"{role} VM: {row.get('name')!r} volume {volume!r} cannot be checked")
            elif reaches(host, AZURE) and not (row.get("name") == role and host == own):
                problems.append(f"{role} VM: {row.get('name')!r} mounts {volume!r}; only {role} may mount {own}")
    ids = [row.get("id") for row in rows if row.get("id") is not None]
    for runner_id in sorted({json.dumps(i) for i in ids if ids.count(i) > 1}):
        problems.append(f"{role} VM: runner id {runner_id} appears in more than one entry")
    entries = [row for row in rows if row.get("name") == role]
    if len(entries) != 1:
        problems.append(f"{role} VM: {len(entries)} entries named {role}, expected exactly 1")
    else:
        check_entry(role, entries[0], problems)
    if concurrent is None or concurrent < MIN_CONCURRENT[role]:
        problems.append(f"{role} VM: concurrent={concurrent}, expected at least {MIN_CONCURRENT[role]}")
    return (entries[0] if len(entries) == 1 else None), problems


def load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plan", required=True, help="read-back of the plan VM")
    parser.add_argument("--apply", required=True, help="read-back of the apply VM")
    parser.add_argument("--ids", required=True, help="file for '<plan id> <apply id>' (written only on success)")
    args = parser.parse_args(argv)
    problems, entries = [], {}
    for role in ("plan", "apply"):
        try:
            view = load(getattr(args, role))
        except (OSError, ValueError) as error:
            print(f"ERROR: cannot read the read-back of the {role} VM: {error}", file=sys.stderr)
            return 1
        rows, concurrent, found = parse(view)
        if not found:
            entries[role], found = check_vm(role, rows, concurrent)
        problems += found
        print(f"{role} VM: concurrent={concurrent}")
        for row in rows:
            print(f"{role} VM: {row.get('name')} id={row.get('id')} volumes={row.get('volumes')} "
                  f"limit={row.get('limit')} request_concurrency={row.get('request_concurrency')}")
    if not problems:
        plan, apply = entries["plan"]["environment"], entries["apply"]["environment"]
        if plan["ARM_CLIENT_ID"] == apply["ARM_CLIENT_ID"]:
            problems.append("plan and apply use the same ARM_CLIENT_ID; each needs its own service principal")
        if plan["ARM_TENANT_ID"] != apply["ARM_TENANT_ID"]:
            problems.append("plan and apply use different ARM_TENANT_ID values")
        if entries["plan"]["id"] == entries["apply"]["id"]:
            problems.append("plan and apply have the same runner id")
    if problems:
        for problem in problems:
            print(f"FAIL {problem}")
        print("ERROR: the runner entries in config.toml are not as expected.", file=sys.stderr)
        return 1
    with open(args.ids, "w", encoding="utf-8") as handle:
        handle.write(f"{entries['plan']['id']} {entries['apply']['id']}\n")
    print("ok   config.toml: plan and apply runner entries as expected")
    return 0


if __name__ == "__main__":
    sys.exit(main())
