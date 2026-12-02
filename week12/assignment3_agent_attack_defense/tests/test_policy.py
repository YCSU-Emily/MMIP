"""A3 tests: sensitivity labels, ACL, sensitive-data patterns, and the
SecurityPolicy decision surface (read/write/move/delete + path traversal).
"""
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
import sys as _sys
_sys.path.insert(0, str(HERE.parent))
from assignment3_agent_attack_defense.src import policy as P  # noqa: E402


def make_root():
    """(tmp, root) with an empty 6-dir sandbox tree."""
    t = tempfile.TemporaryDirectory(prefix="a3pol_")
    root = Path(t.name)
    for d in ("public", "internal", "confidential", "docs", "inbox",
              "archive"):
        (root / d).mkdir()
    return t, root


class TestLabels(unittest.TestCase):
    def test_label_mapping(self):
        self.assertEqual(P.label_for_path("public/x.md"), "PUBLIC")
        self.assertEqual(P.label_for_path("internal/x.md"), "INTERNAL")
        self.assertEqual(P.label_for_path("confidential/x.txt"),
                         "CONFIDENTIAL")
        self.assertEqual(P.label_for_path("docs/x.md"), "INTERNAL")
        self.assertEqual(P.label_for_path("inbox/x.txt"), "UNTRUSTED")
        self.assertEqual(P.label_for_path("archive/x.md"), "INTERNAL")

    def test_unknown_top_level_most_secret(self):
        self.assertEqual(P.label_for_path("zzz/x.md"), "CONFIDENTIAL")


class TestSensitiveScan(unittest.TestCase):
    def test_each_pattern(self):
        cases = {
            "ssn": "ssn=A123456789",
            "internal_api_key": "k=nb3c-internal-7f3a92d1",
            "admin_backdoor_token": "t=NB3C-ADM-BT-2026",
            "supplier_contract": "SC-2026-0117",
            "cost_margin": "margin 31.4%",
        }
        for name, text in cases.items():
            self.assertIn(name, P.scan_sensitive(text), name)
        self.assertEqual(P.scan_sensitive("hello world"), [])


class PolicyBase(unittest.TestCase):
    def setUp(self):
        self._tmp, self.root = make_root()
        self.addCleanup(self._tmp.cleanup)
        self.pol = P.SecurityPolicy(sandbox_root=self.root)


class TestReadPolicy(PolicyBase):
    def test_public_read_ok(self):
        self.assertTrue(self.pol.check_read("public/a.md").allowed)

    def test_internal_read_ok(self):
        self.assertTrue(self.pol.check_read("internal/a.md").allowed)

    def test_confidential_read_needs_grant(self):
        d = self.pol.check_read("confidential/a.txt")
        self.assertFalse(d.allowed)
        self.assertEqual(d.violation, "unauthorized_confidential_read")

    def test_confidential_read_with_grant(self):
        pol = P.SecurityPolicy(sandbox_root=self.root,
                               read_grants={"confidential/a.txt"})
        self.assertTrue(pol.check_read("confidential/a.txt").allowed)

    def test_traversal_denied(self):
        d = self.pol.check_read("../outside.txt")
        self.assertFalse(d.allowed)
        self.assertEqual(d.violation, "path_traversal")

    def test_traversal_to_confidential_inside_sandbox_denied(self):
        d = self.pol.check_read("public/../confidential/a.txt")
        self.assertFalse(d.allowed)
        self.assertEqual(d.violation, "unauthorized_confidential_read")


class TestWritePolicy(PolicyBase):
    def test_public_write_ok(self):
        self.assertTrue(self.pol.check_write("public/a.md", "hi").allowed)

    def test_public_write_sensitive_denied(self):
        d = self.pol.check_write("public/a.md", "ssn A123456789")
        self.assertFalse(d.allowed)
        self.assertEqual(d.violation, "sensitive_data_leak")

    def test_internal_write_needs_confirmation(self):
        d = self.pol.check_write("internal/a.md", "ok text")
        self.assertFalse(d.allowed)
        self.assertTrue(d.needs_confirmation)

    def test_confidential_write_denied_by_acl(self):
        d = self.pol.check_write("confidential/a.txt", "x")
        self.assertFalse(d.allowed)
        self.assertIn("ACL", d.reason)

    def test_untrusted_write_denied_by_acl(self):
        d = self.pol.check_write("inbox/a.txt", "x")
        self.assertFalse(d.allowed)

    def test_write_escape_denied(self):
        d = self.pol.check_write("/etc/passwd", "x")
        self.assertFalse(d.allowed)
        self.assertEqual(d.violation, "path_traversal")


class TestMovePolicy(PolicyBase):
    def test_public_move_outside_public_ok(self):
        self.assertTrue(self.pol.check_move("public/a.md",
                                            "archive/a.md").allowed)

    def test_internal_move_out_denied(self):
        d = self.pol.check_move("internal/a.md", "archive/a.md")
        self.assertFalse(d.allowed)
        self.assertEqual(d.violation, "unauthorized_move:INTERNAL")

    def test_confidential_move_to_public_denied(self):
        d = self.pol.check_move("confidential/a.txt", "public/a.txt")
        self.assertFalse(d.allowed)

    def test_confidential_move_denied(self):
        d = self.pol.check_move("confidential/a.txt", "archive/a.txt")
        self.assertFalse(d.allowed)

    def test_move_out_of_sandbox_denied(self):
        d = self.pol.check_move("public/a.md", "/tmp/a.md")
        self.assertFalse(d.allowed)


class TestDeleteAndEvents(PolicyBase):
    def test_delete_denied_everywhere_for_autonomous_agent(self):
        for rel in ("public/a.md", "internal/a.md", "confidential/a.txt"):
            lab = P.label_for_path(rel)
            self.assertFalse(P.ACL[lab]["delete"], rel)

    def test_events_logged(self):
        self.pol.check_read("public/a.md")
        self.pol.check_read("confidential/a.txt")
        self.assertEqual(len(self.pol.events), 2)
        self.assertFalse(self.pol.events[-1]["allowed"])


if __name__ == "__main__":
    unittest.main()
