import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "setup"))

import list_leftovers  # noqa: E402


def write(directory, name, resources):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(resources, fh)
    return path


class ListLeftoversTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_empty_groups_pass(self):
        a = write(self.tmp.name, "rg-course-00.json", [])
        b = write(
            self.tmp.name,
            "rg-course-01.json",
            [
                {"name": "rg-course-01", "type": "Microsoft.Consumption/budgets"},
                {"name": "x", "type": "Microsoft.Authorization/roleAssignments"},
            ],
        )
        leftovers = list_leftovers.find_leftovers([a, b])
        self.assertEqual(leftovers, {})
        self.assertEqual(list_leftovers.main([a, b]), 0)

    def test_reports_leftover_nsg(self):
        a = write(self.tmp.name, "rg-course-00.json", [])
        b = write(
            self.tmp.name,
            "rg-course-01.json",
            [
                {"name": "nsg-demo", "type": "Microsoft.Network/networkSecurityGroups"},
                {"name": "bgt", "type": "microsoft.consumption/budgets"},
            ],
        )
        leftovers = list_leftovers.find_leftovers([a, b])
        self.assertEqual(list(leftovers), ["rg-course-01"])
        self.assertEqual(
            [r["name"] for r in leftovers["rg-course-01"]], ["nsg-demo"]
        )
        self.assertEqual(list_leftovers.main([a, b]), 1)

    def test_ignores_nothing_else(self):
        resources = [
            {"name": "st", "type": "Microsoft.Storage/storageAccounts"},
            {"name": "vnet", "type": "Microsoft.Network/virtualNetworks"},
            {"name": "unknown", "type": "Microsoft.Consumption/somethingElse"},
            {"name": "notype"},
        ]
        a = write(self.tmp.name, "rg-course-02.json", resources)
        leftovers = list_leftovers.find_leftovers([a])
        self.assertEqual(len(leftovers["rg-course-02"]), 4)

    def test_invalid_input_fails_closed(self):
        path = os.path.join(self.tmp.name, "rg-course-03.json")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        self.assertEqual(list_leftovers.main([path]), 2)
        missing = os.path.join(self.tmp.name, "missing.json")
        self.assertEqual(list_leftovers.main([missing]), 2)


if __name__ == "__main__":
    unittest.main()
