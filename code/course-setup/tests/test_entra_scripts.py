import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from harness import P00, P01, az_calls, make_stub_bin, sha256, stub_env, write_csv

ENTRA = Path(__file__).resolve().parents[1] / "setup" / "entra"
NAMES = ("invite_guests.sh", "course_accounts.sh", "remove_identities.sh", "object_ids.sh")


def read(name):
    return (ENTRA / name).read_text()


class EntraScriptTests(unittest.TestCase):
    def test_scripts_use_sandbox_profile(self):
        for name in NAMES:
            self.assertIn('AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure}"', read(name), name)

    def test_strict_mode(self):
        for name in NAMES:
            self.assertIn("set -euo pipefail", read(name), name)

    def test_scripts_are_valid_bash(self):
        for name in NAMES:
            result = subprocess.run(["bash", "-n", str(ENTRA / name)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, f"{name}: {result.stderr}")

    def test_invite_script_has_no_password(self):
        text = read("invite_guests.sh")
        self.assertNotRegex(text.lower(), r"password")
        self.assertIn("az rest", text)
        self.assertIn("/v1.0/invitations", text)
        self.assertIn("POST", text)

    def test_course_accounts_force_password_change(self):
        text = read("course_accounts.sh")
        self.assertIn("forceChangePasswordNextSignIn", text)
        self.assertRegex(text, r"forceChangePasswordNextSignIn['\"]?\s*:\s*True")
        self.assertIn("openssl rand", text)
        self.assertIn("/v1.0/users", text)

    def test_no_token_is_read_or_echoed(self):
        for name in NAMES:
            text = read(name)
            self.assertNotIn("get-access-token", text, name)
            self.assertNotRegex(text, r"(?i)(echo|printf)[^\n]*token", name)

    def test_passwords_are_never_written_to_files_or_logs(self):
        text = read("course_accounts.sh")
        self.assertNotRegex(text, r">>?\s*[^&\s]*\.(log|txt|csv)")
        self.assertNotIn("set -x", text)

    def test_body_goes_through_a_pipe_not_a_file(self):
        text = read("course_accounts.sh")
        self.assertIn("--body @-", text)
        self.assertNotIn("mktemp", text)
        self.assertNotIn("body.json", text)

    def test_csv_is_parsed_with_python_csv_module(self):
        for name in NAMES:
            text = read(name)
            self.assertIn("csv_rows.py", text, name)
            self.assertNotIn("IFS=,", text, name)

    def test_no_debug_hint_in_docs(self):
        self.assertIn("--debug", read("invite_guests.sh"))

    def test_no_environment_specific_values(self):
        for name in NAMES:
            text = read(name)
            self.assertNotRegex(text, r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", name)
            self.assertNotRegex(text, r"\.onmicrosoft\.com", name)


class CsvRowsTests(unittest.TestCase):
    def run_helper(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.csv"
            path.write_text(text)
            return subprocess.run([sys.executable, str(ENTRA / "csv_rows.py"), str(path)], capture_output=True, text=True)

    def test_quoted_fields_with_commas(self):
        result = self.run_helper('nn,name,email\n00,"Muster, Erika",e@example.invalid\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "00\te@example.invalid\tMuster, Erika\n")

    def test_rejects_bad_rows(self):
        for text in ("00,Name\n", "0,N,a@example.invalid\n", "00,N,bad\n", "00,N,a'b@example.invalid\n",
                     "00,N,a@example.invalid\n00,M,b@example.invalid\n", "00,N\tX,a@example.invalid\n", ""):
            self.assertEqual(self.run_helper(text).returncode, 1, text)



DOMAIN = "example.invalid"
PASSWORD_LINE = re.compile(r"^(\d\d) (course-\d\d@example\.invalid)  one-time password: (\S+)$")
ID_LINE = re.compile(r"^(\d\d) (id-[0-9a-f]{8})$")


class EntraBehaviourCase(unittest.TestCase):
    """Runs the Entra scripts against the stub az (nothing reaches Graph)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.bin = make_stub_bin(self.dir, ("az",))
        self.csv = write_csv(self.dir, [P00, P01])

    def run_script(self, name, args, config=None, answer="yes\n"):
        (self.dir / "az_config.json").write_text(json.dumps(config or {}))
        (self.dir / "az_calls.jsonl").unlink(missing_ok=True)
        result = subprocess.run(["bash", str(ENTRA / name), *args], input=answer, env=stub_env(self.dir, self.bin),
                                capture_output=True, text=True, timeout=60)
        result.calls = az_calls(self.dir)
        return result

    def deletes(self, result):
        return [call["url"].rsplit("/", 1)[1] for call in result.calls if call.get("method") == "DELETE"]


class InviteGuestsBehaviourTests(EntraBehaviourCase):
    def test_invites_and_prints_object_ids(self):
        result = self.run_script("invite_guests.sh", [str(self.csv)])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([c["invited"] for c in result.calls], [P00[2], P01[2]])
        self.assertEqual([ID_LINE.match(line).group(1) for line in result.stdout.splitlines()], ["00", "01"])

    def test_failed_invitation_fails_the_run(self):
        result = self.run_script("invite_guests.sh", [str(self.csv)], {"post_fail": [P00[2]]})
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAILED participant 00", result.stderr)
        self.assertEqual([ID_LINE.match(line).group(1) for line in result.stdout.splitlines()], ["01"])


class CourseAccountsBehaviourTests(EntraBehaviourCase):
    def test_object_ids_first_then_passwords(self):
        result = self.run_script("course_accounts.sh", [str(self.csv), DOMAIN])
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        id_rows = [i for i, line in enumerate(lines) if ID_LINE.match(line)]
        password_rows = [i for i, line in enumerate(lines) if PASSWORD_LINE.match(line)]
        self.assertEqual(len(id_rows), 2)
        self.assertEqual(len(password_rows), 2)
        self.assertLess(max(id_rows), min(password_rows), "object IDs in one block before the passwords")
        self.assertEqual([line for line in lines[:min(password_rows)] if "one-time password:" in line], [],
                         "no password before the password block")
        self.assertTrue(all(PASSWORD_LINE.match(line) for line in lines[min(password_rows):]), lines)
        sent = {call["upn"]: call for call in result.calls}
        for line in (lines[i] for i in password_rows):
            nn, upn, password = PASSWORD_LINE.match(line).groups()
            self.assertEqual(sent[upn]["password_sha256"], sha256(password), "printed password is the one sent")
            self.assertIs(sent[upn]["forceChange"], True)
            self.assertEqual(sent[upn]["mailNickname"], f"course-{nn}")
        self.assertEqual({ID_LINE.match(lines[i]).group(1) for i in id_rows}, {"00", "01"})

    def test_failed_account_fails_the_run(self):
        result = self.run_script("course_accounts.sh", [str(self.csv), DOMAIN],
                                 {"post_fail": [f"course-00@{DOMAIN}"]})
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAILED participant 00", result.stderr)
        self.assertEqual([PASSWORD_LINE.match(line).group(1) for line in result.stdout.splitlines()
                          if PASSWORD_LINE.match(line)], ["01"])

    def test_interrupt_still_prints_created_accounts(self):
        for sig in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(sig.name):
                (self.dir / "az_config.json").write_text(json.dumps({"post_wait": [f"course-01@{DOMAIN}"]}))
                (self.dir / "az_calls.jsonl").unlink(missing_ok=True)
                proc = subprocess.Popen(["bash", str(ENTRA / "course_accounts.sh"), str(self.csv), DOMAIN],
                                        env=stub_env(self.dir, self.bin), stdin=subprocess.DEVNULL,
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                        start_new_session=True)
                try:
                    deadline = time.time() + 20
                    while not any(c.get("upn") == f"course-01@{DOMAIN}" for c in az_calls(self.dir)):
                        self.assertLess(time.time(), deadline, "the second request never started")
                        time.sleep(0.05)
                    os.killpg(proc.pid, sig)  # like Ctrl-C in a terminal: the whole process group
                    out, err = proc.communicate(timeout=30)
                finally:
                    if proc.poll() is None:
                        os.killpg(proc.pid, signal.SIGKILL)
                        proc.communicate()
                self.assertNotEqual(proc.returncode, 0)
                lines = out.splitlines()
                id_rows = [i for i, line in enumerate(lines) if ID_LINE.match(line)]
                password_rows = [i for i, line in enumerate(lines) if PASSWORD_LINE.match(line)]
                self.assertEqual([ID_LINE.match(lines[i]).group(1) for i in id_rows], ["00"], out)
                self.assertEqual(len(password_rows), 1, out)
                self.assertLess(max(id_rows), min(password_rows))
                _, upn, password = PASSWORD_LINE.match(lines[password_rows[0]]).groups()
                sent = [c for c in az_calls(self.dir) if c.get("upn") == upn][0]
                self.assertEqual(sent["password_sha256"], sha256(password))
                self.assertIn("ERROR: interrupted", err)
                self.assertIn("the request for participant 01 was interrupted", err)
                self.assertEqual(proc.returncode, 130 if sig == signal.SIGINT else 143)

    def test_request_ended_by_a_signal_stops_the_run(self):
        csv = write_csv(self.dir, [P00, P01, ("02", "Third Person", "third.person@example.invalid")])
        result = self.run_script("course_accounts.sh", [str(csv), DOMAIN], {"post_killed": [f"course-01@{DOMAIN}"]})
        self.assertEqual(result.returncode, 143)
        self.assertIn("ERROR: interrupted", result.stderr)
        self.assertIn("the request for participant 01 was interrupted", result.stderr)
        self.assertNotIn(f"course-02@{DOMAIN}", [c.get("upn") for c in result.calls], "no further account is created")
        self.assertEqual([PASSWORD_LINE.match(line).group(1) for line in result.stdout.splitlines()
                          if PASSWORD_LINE.match(line)], ["00"])

    def test_invalid_domain_is_rejected(self):
        result = self.run_script("course_accounts.sh", [str(self.csv), "bad domain'"])
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.calls, [])


def guest(nn_email, object_id, user_type="Guest", created="2026-11-20T10:00:00Z"):
    return {"id": object_id, "mail": nn_email, "userType": user_type, "userPrincipalName": "x#EXT#@example.invalid",
            "mailNickname": "x", "createdDateTime": created}


def account(upn, object_id, nick=None):
    return {"id": object_id, "userPrincipalName": upn, "mailNickname": nick or upn.split("@")[0], "userType": "Member",
            "mail": None}


class RemoveIdentitiesBehaviourTests(EntraBehaviourCase):
    """O3: exact matches only, lookups fail closed, failures end with exit 1."""

    def rules(self, **override):
        rules = {
            "guest00": {"match": f"mail eq '{P00[2]}'", "response": {"value": [guest(P00[2].upper(), "g-00")]}},
            "account00": {"match": f"userPrincipalName eq 'course-00@{DOMAIN}'",
                          "response": {"value": [account(f"course-00@{DOMAIN}", "a-00")]}},
        }
        rules.update(override)
        return {"get": list(rules.values())}

    def test_removes_exact_matches(self):
        result = self.run_script("remove_identities.sh", [str(self.csv), DOMAIN], self.rules())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(self.deletes(result)), ["a-00", "g-00"])
        filters = [p for call in result.calls if call.get("method") == "GET" for p in call["url_parameters"]
                   if p.startswith("$filter=")]
        self.assertIn(f"$filter=userPrincipalName eq 'course-01@{DOMAIN}' and mailNickname eq 'course-01' "
                      "and userType eq 'Member'", filters)
        self.assertIn(f"$filter=userType eq 'Guest' and mail eq '{P01[2]}'", filters)
        self.assertIn("removed guest of participant 00", result.stdout)
        self.assertIn("removed course account 00", result.stdout)

    def test_needs_domain_and_confirmation(self):
        result = self.run_script("remove_identities.sh", [str(self.csv)], self.rules())
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.calls, [])
        for answer in ("no\n", "", "YES\n", "yes please\n"):
            with self.subTest(answer):
                result = self.run_script("remove_identities.sh", [str(self.csv), DOMAIN], self.rules(), answer=answer)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(self.deletes(result), [])

    def test_targets_are_shown_before_the_question(self):
        """P1-M6: the trainer confirms only after seeing every exact target (house rule)."""
        result = self.run_script("remove_identities.sh", [str(self.csv), DOMAIN], self.rules(), answer="no\n")
        out = result.stdout
        question = out.index("Type yes")
        self.assertLess(out.index(f"guest of participant 00: {P00[2].upper()} (object g-00, created 2026-11-20"),
                        question, out)
        self.assertLess(out.index(f"course account 00: course-00@{DOMAIN} (object a-00, created -)"), question, out)
        self.assertLess(out.index("2 identities will be deleted"), question, out)
        gets = [call for call in result.calls if call.get("method") == "GET"]
        self.assertEqual(len(gets), 4, "all lookups ran before the question")
        self.assertTrue(all("createdDateTime" in call["url_parameters"][-1] for call in gets), gets)

    def test_nothing_to_delete_asks_nothing(self):
        result = self.run_script("remove_identities.sh", [str(self.csv), DOMAIN], {"get": []}, answer="")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("nothing to delete", result.stdout)
        self.assertNotIn("Type yes", result.stdout)
        self.assertEqual(self.deletes(result), [])

    def test_failed_lookup_aborts_before_any_deletion(self):
        failing = {"guest00": {"match": f"mail eq '{P00[2]}'", "response": "error"},
                   "account00": {"match": f"userPrincipalName eq 'course-00@{DOMAIN}'", "response": "error"},
                   "guest01 (after the matches of 00)": {"match": f"mail eq '{P01[2]}'", "response": "error"},
                   "guest00 (request fails after printing a matching body)": {
                       "match": f"mail eq '{P00[2]}'", "response": {"value": [guest(P00[2], "g-00")]}, "exit": 1}}
        for label, rule in failing.items():
            with self.subTest(label):
                key = label.split()[0]
                result = self.run_script("remove_identities.sh", [str(self.csv), DOMAIN], self.rules(**{key: rule}))
                self.assertEqual(result.returncode, 1)
                self.assertIn("ERROR", result.stderr)
                self.assertEqual(self.deletes(result), [])

    def test_unexpected_result_aborts_before_any_deletion(self):
        cases = {
            "other domain": {"account00": {"match": f"userPrincipalName eq 'course-00@{DOMAIN}'",
                                           "response": {"value": [account("course-00@other.invalid", "a-x")]}}},
            "other nickname": {"account00": {"match": f"userPrincipalName eq 'course-00@{DOMAIN}'",
                                             "response": {"value": [account(f"course-00@{DOMAIN}", "a-x", "course-01")]}}},
            "guest as account": {"account00": {"match": f"userPrincipalName eq 'course-00@{DOMAIN}'",
                                               "response": {"value": [dict(account(f"course-00@{DOMAIN}", "a-x"),
                                                                           userType="Guest")]}}},
            "member as guest": {"guest00": {"match": f"mail eq '{P00[2]}'",
                                            "response": {"value": [guest(P00[2], "g-x", "Member")]}}},
            "other mail": {"guest00": {"match": f"mail eq '{P00[2]}'",
                                       "response": {"value": [guest("other@example.invalid", "g-x")]}}},
            "paged": {"guest00": {"match": f"mail eq '{P00[2]}'",
                                  "response": {"value": [], "@odata.nextLink": "https://graph.example.invalid/next"}}},
            "odd id": {"guest00": {"match": f"mail eq '{P00[2]}'",
                                   "response": {"value": [guest(P00[2], "../me")]}}},
            "odd creation time": {"guest00": {"match": f"mail eq '{P00[2]}'",
                                              "response": {"value": [guest(P00[2], "g-00", created="x\ty")]}}},
        }
        for label, override in cases.items():
            with self.subTest(label):
                result = self.run_script("remove_identities.sh", [str(self.csv), DOMAIN], self.rules(**override))
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(self.deletes(result), [])

    def test_failed_deletion_fails_the_run(self):
        config = self.rules()
        config["delete_fail"] = ["g-00"]
        result = self.run_script("remove_identities.sh", [str(self.csv), DOMAIN], config)
        self.assertEqual(result.returncode, 1)
        self.assertIn("a-00", self.deletes(result))
        self.assertIn("could not delete guest of participant 00", result.stderr)


class ObjectIdsBehaviourTests(EntraBehaviourCase):
    """Reuses existing identities: reads only, prints one id per participant, names the missing ones."""

    GUEST00 = {"match": f"mail eq '{P00[2]}'", "response": {"value": [guest(P00[2], "g-00")]}}
    ACCOUNT01 = {"match": f"userPrincipalName eq 'course-01@{DOMAIN}'",
                 "response": {"value": [account(f"course-01@{DOMAIN}", "a-01")]}}

    def lookup(self, *rules):
        return self.run_script("object_ids.sh", [str(self.csv), DOMAIN], {"get": list(rules)}, answer="")

    def test_guest_or_account_gives_the_id_and_nothing_is_written(self):
        result = self.lookup(self.GUEST00, self.ACCOUNT01)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["00 g-00", "01 a-01"])
        self.assertEqual({call.get("method") for call in result.calls}, {"GET"})

    def test_missing_participant_is_named_and_fails(self):
        result = self.lookup(self.GUEST00)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines(), ["00 g-00"])
        self.assertIn("missing: 01", result.stderr)

    def test_guest_and_account_for_one_participant_fails(self):
        both = {"match": f"userPrincipalName eq 'course-00@{DOMAIN}'",
                "response": {"value": [account(f"course-00@{DOMAIN}", "a-00")]}}
        result = self.lookup(self.GUEST00, both, self.ACCOUNT01)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("00 ", result.stdout)
        self.assertIn("FAIL participant 00", result.stderr)

    def test_failed_or_inexact_lookup_fails(self):
        cases = {"error": {"match": f"mail eq '{P00[2]}'", "response": "error"},
                 "other mail": {"match": f"mail eq '{P00[2]}'",
                                "response": {"value": [guest("other@example.invalid", "g-x")]}}}
        for label, rule in cases.items():
            with self.subTest(label):
                result = self.lookup(rule, self.ACCOUNT01)
                self.assertEqual(result.returncode, 1)
                self.assertNotIn("g-x", result.stdout)
                self.assertIn("FAIL participant 00", result.stderr)


if __name__ == "__main__":
    unittest.main()
