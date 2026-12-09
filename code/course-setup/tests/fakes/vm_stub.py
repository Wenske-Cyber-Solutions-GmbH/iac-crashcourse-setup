"""Test-only stand-ins for chown and gitlab-rails on the GitLab VM; logs to $VM_STUB_DIR."""
import json
import os
import shutil
import stat
import sys
from pathlib import Path

STATE = Path(os.environ["VM_STUB_DIR"])


def record(name, entry):
    with open(STATE / f"{name}.jsonl", "a") as handle:
        handle.write(json.dumps(entry) + "\n")


def main():
    name, args = sys.argv[1], sys.argv[2:]
    if name == "chown":
        record("chown", args)
        return 1 if os.environ.get("VM_STUB_CHOWN_FAIL") else 0
    script = Path(args[-1])
    record("gitlab_rails", {
        "args": args,
        "file_mode": oct(stat.S_IMODE(script.stat().st_mode)),
        "dir_mode": oct(stat.S_IMODE(script.parent.stat().st_mode)),
        "dir": str(script.parent),
    })
    shutil.copy(script, STATE / "captured.rb")
    print("ruby ran")
    return int(os.environ.get("VM_STUB_EXIT", "0"))


if __name__ == "__main__":
    sys.exit(main())
