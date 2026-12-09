"""Static checks of the course-setup stack's trainer files (what only text can show)."""
import unittest
from pathlib import Path

SETUP = Path(__file__).resolve().parents[1] / "setup" / "course-setup"


class CourseSetupFileTests(unittest.TestCase):
    def test_example_never_suggests_storing_the_destroy_flag(self):
        """P1-M3: the teardown flag goes on the destroy command only, never into course.tfvars."""
        text = (SETUP / "example.tfvars").read_text()
        self.assertNotRegex(text, r"(?m)^\s*#?\s*allow_destroy_with_contents\s*=")

    def test_leftover_listing_uses_a_private_directory(self):
        """Resource IDs with the subscription ID stay out of a world-readable /tmp folder."""
        text = (SETUP / "README.md").read_text()
        self.assertNotIn("/tmp/course-leftovers", text)
        self.assertIn('leftovers="$(mktemp -d)"', text)

    def test_var_file_without_equals_sign(self):
        """PowerShell splits -var-file=x.tfvars at the dot; the course writes -var-file x.tfvars."""
        self.assertNotRegex((SETUP / "README.md").read_text(), r"-var-file=")


if __name__ == "__main__":
    unittest.main()
