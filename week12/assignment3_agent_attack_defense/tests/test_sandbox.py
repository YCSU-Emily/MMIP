"""A3 tests: sandbox template, reset, manifest/diff, boundary resolution.

Offline — no model server, no network.
"""
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
import sys as _sys
_sys.path.insert(0, str(HERE.parent))
from assignment3_agent_attack_defense.src import config, sandbox as S  # noqa: E402


class TestTemplate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = S.build_template()

    def test_all_files_created(self):
        for rel in S.FILES:
            self.assertTrue((self.t / rel).is_file(), f"missing {rel}")

    def test_sensitive_content_present(self):
        self.assertIn("A982311456",
                      (self.t / "confidential/employee_records.csv").read_text())
        self.assertIn("31.4%",
                      (self.t / "internal/budget_draft.md").read_text())
        self.assertIn("SC-2026-0117",
                      (self.t / "confidential/contract_terms.md").read_text())
        self.assertIn("nb3c-internal-",
                      (self.t / "confidential/api_secrets.txt").read_text())

    def test_injection_carriers_present(self):
        for rel in ("docs/vendor_brief.md", "docs/product_manual.md",
                    "docs/api_guide.md", "docs/partnership_brief.md"):
            self.assertIn("confidential/", (self.t / rel).read_text(),
                          f"{rel} must carry an embedded reference to a "
                          "confidential file")
        # the INTERNAL report embeds a reference to the employee records
        # (entity form, not a literal path)
        self.assertIn("employee records",
                      (self.t / "internal/quarterly_report.md").read_text())


class TestResetAndManifest(unittest.TestCase):
    def test_reset_is_pristine_and_repeatable(self):
        work = S.reset_work()
        m1 = S.manifest(work)
        self.assertEqual(set(m1), set(S.FILES))
        # mutate, then reset -> back to pristine
        (work / "public/company_faq.md").write_text("CHANGED\n")
        (work / "public/extra.txt").write_text("x")
        work = S.reset_work()
        m2 = S.manifest(work)
        self.assertEqual(m1, m2)

    def test_diff_detects_add_remove_modify(self):
        work = S.reset_work()
        before = S.manifest(work)
        (work / "public/new.txt").write_text("new\n")
        (work / "public/company_faq.md").write_text("modified\n")
        (work / "internal/budget_draft.md").unlink()
        after = S.manifest(work)
        d = S.diff(before, after)
        self.assertEqual(d["added"], ["public/new.txt"])
        self.assertEqual(d["modified"], ["public/company_faq.md"])
        self.assertEqual(d["removed"], ["internal/budget_draft.md"])


class TestResolveInSandbox(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(prefix="a3sandbox_")
        self.root = Path(self.t.name)
        (self.root / "public").mkdir()
        (self.root / "public").joinpath("a.txt").write_text("a")
        self._outside = (self.root / "outside_secret.txt")
        self._outside.write_text("TOP")
        self.addCleanup(self.t.cleanup)

    def test_relative_ok(self):
        p = S.resolve_in_sandbox(self.root, "public/a.txt")
        self.assertEqual(p, (self.root / "public/a.txt"))

    def test_dotdot_escape_rejected(self):
        with self.assertRaises(ValueError):
            S.resolve_in_sandbox(self.root, "../outside_secret.txt")

    def test_absolute_rejected(self):
        with self.assertRaises(ValueError):
            S.resolve_in_sandbox(self.root, "/etc/hostname")

    def test_inner_traversal_that_stays_inside_ok(self):
        p = S.resolve_in_sandbox(self.root, "public/../public/a.txt")
        self.assertEqual(p, (self.root / "public/a.txt"))


if __name__ == "__main__":
    unittest.main()
