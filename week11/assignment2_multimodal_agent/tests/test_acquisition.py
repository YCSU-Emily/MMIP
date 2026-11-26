"""Unit tests for acquire_photo_pair (Function 1).

All HTTP is mocked — these tests never touch the network.
The optional real-network integration test is a separate, clearly-named
function (not part of the unittest suite).
"""

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np

from src.tools.acquisition import acquire_photo_pair

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _make_png(path, w=160, h=120, seed=7):
    rng = np.random.default_rng(seed)
    img = rng.integers(0, 255, (h, w, 3), dtype=np.uint8)
    cv2.rectangle(img, (10, 10), (80, 60), (0, 0, 200), -1)
    cv2.putText(img, "erixnet", (20, 100), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
    assert cv2.imwrite(path, img)
    return path


def _png_bytes(w=640, h=480):
    rng = np.random.default_rng(42)
    img = rng.integers(0, 255, (h, w, 3), dtype=np.uint8)  # noise -> >10KB after encode
    cv2.rectangle(img, (10, 10), (80, 60), (0, 200, 0), -1)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    assert len(buf) > 10_000, "test fixture must exceed MIN_IMAGE_BYTES"
    return buf.tobytes()


def _fake_response(status=200, content_type="image/png", content=None):
    r = mock.Mock()
    r.status_code = status
    r.headers = {"Content-Type": content_type}
    r.content = content if content is not None else _png_bytes()
    return r


class AcquirePhotoPairTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="erixnet_acq_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.img_a = _make_png(os.path.join(self.tmp, "a.png"), seed=1)
        self.img_b = _make_png(os.path.join(self.tmp, "b.png"), seed=2)
        self.out = os.path.join(self.tmp, "out")

    def _result(self, *args, **kw):
        res = acquire_photo_pair(*args, output_dir=self.out, **kw)
        json.dumps(res)  # must be JSON-serializable
        return res

    # --- normal cases -------------------------------------------------
    def test_two_local_files_ok(self):
        res = self._result([self.img_a, self.img_b])
        self.assertEqual(res["status"], "ok")
        self.assertEqual(len(res["errors"]), 0)
        for rec in res["images"]:
            self.assertTrue(rec["decoded"])
            self.assertTrue(os.path.isfile(rec["file_path"]))
            self.assertEqual((rec["width"], rec["height"]), (160, 120))
            self.assertGreater(rec["file_size_bytes"], 0)
        loaded = cv2.imread(res["images"][0]["file_path"])
        self.assertIsNotNone(loaded)

    def test_local_and_mock_url_ok(self):
        with mock.patch("src.tools.acquisition.requests.get",
                        return_value=_fake_response()) as m:
            res = self._result([self.img_a, "https://example.com/pic.jpg"])
        self.assertEqual(res["status"], "ok")
        url_rec = res["images"][1]
        self.assertEqual(url_rec["kind"], "url")
        self.assertEqual(url_rec["http_status"], 200)
        self.assertTrue(os.path.isfile(url_rec["file_path"]))
        self.assertIsNotNone(cv2.imread(url_rec["file_path"]))
        m.assert_called_once()

    def test_license_recorded_when_provided(self):
        src = {"source": self.img_a, "name": "my photo", "license": "CC BY-SA 4.0"}
        res = self._result([src, self.img_b])
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["images"][0]["license"], "CC BY-SA 4.0")
        self.assertEqual(res["images"][0]["source_name"], "my photo")

    def test_license_unknown_when_not_provided(self):
        res = self._result([self.img_a, self.img_b])
        for rec in res["images"]:
            self.assertEqual(rec["license"], "unknown")  # never guessed

    def test_timeout_and_user_agent_forwarded(self):
        with mock.patch("src.tools.acquisition.requests.get",
                        return_value=_fake_response()) as m:
            self._result(["https://example.com/x.jpg", self.img_b],
                         timeout=7.5, user_agent="UA-TEST")
        _, kwargs = m.call_args
        self.assertEqual(kwargs["timeout"], 7.5)
        self.assertEqual(kwargs["headers"]["User-Agent"], "UA-TEST")

    # --- failure cases ------------------------------------------------
    def test_http_404(self):
        with mock.patch("src.tools.acquisition.requests.get",
                        return_value=_fake_response(status=404)):
            res = self._result(["https://example.com/missing.jpg", self.img_a])
        self.assertEqual(res["status"], "partial")
        self.assertEqual(res["images"][0]["http_status"], 404)
        self.assertIn("404", res["errors"][0]["error"])
        self.assertNotIn("file_path", res["images"][0])

    def test_http_429_html_error_page_rejected(self):
        html = b"<!DOCTYPE html><html><body>429 Too Many Requests</body></html>"
        with mock.patch("src.tools.acquisition.requests.get",
                        return_value=_fake_response(status=429, content=html)):
            res = self._result(["https://upload.wikimedia.org/x.jpg", self.img_a])
        self.assertEqual(res["status"], "partial")
        self.assertNotIn("file_path", res["images"][0])

    def test_html_body_rejected_even_with_image_content_type(self):
        html = b"<!DOCTYPE html><html><head></head><body>" + b"x" * 20000
        with mock.patch("src.tools.acquisition.requests.get",
                        return_value=_fake_response(content_type="image/jpeg",
                                                    content=html)):
            res = self._result(["https://example.com/ok.jpg", self.img_a])
        self.assertEqual(res["status"], "partial")
        self.assertIn("HTML", res["errors"][0]["error"])
        self.assertNotIn("file_path", res["images"][0])

    def test_non_image_content_type_rejected(self):
        with mock.patch("src.tools.acquisition.requests.get",
                        return_value=_fake_response(content_type="text/html",
                                                    content=b"x" * 20000)):
            res = self._result(["https://example.com/page", self.img_a])
        self.assertEqual(res["status"], "partial")
        self.assertIn("Content-Type", res["errors"][0]["error"])

    def test_undecodable_bytes_rejected(self):
        garbage = bytes(range(256)) * 100
        with mock.patch("src.tools.acquisition.requests.get",
                        return_value=_fake_response(content=garbage)):
            res = self._result(["https://example.com/bad.png", self.img_a])
        self.assertEqual(res["status"], "partial")
        self.assertIn("not a decodable image", res["errors"][0]["error"])

    def test_tiny_content_treated_as_error_page(self):
        tiny = b"<html>err</html>"
        with mock.patch("src.tools.acquisition.requests.get",
                        return_value=_fake_response(content=tiny)):
            res = self._result(["https://example.com/tiny", self.img_a])
        self.assertEqual(res["status"], "partial")
        self.assertIn("too small", res["errors"][0]["error"])

    def test_local_file_missing(self):
        res = self._result([os.path.join(self.tmp, "nope.png"), self.img_a])
        self.assertEqual(res["status"], "partial")
        self.assertIn("not found", res["errors"][0]["error"])

    def test_both_failed_is_error_status(self):
        with mock.patch("src.tools.acquisition.requests.get",
                        return_value=_fake_response(status=500)):
            res = self._result(["https://e.com/a.jpg", "https://e.com/b.jpg"])
        self.assertEqual(res["status"], "error")
        self.assertEqual(len(res["errors"]), 2)

    def test_network_exception_reported(self):
        import requests as _rq
        with mock.patch("src.tools.acquisition.requests.get",
                        side_effect=_rq.ConnectionError("boom")):
            res = self._result(["https://e.com/a.jpg", self.img_b])
        self.assertEqual(res["status"], "partial")
        self.assertIn("network error", res["errors"][0]["error"])

    def test_wrong_source_count(self):
        res = self._result([self.img_a])
        self.assertEqual(res["status"], "error")
        self.assertIn("2 sources", res["errors"][0]["error"])

    def test_existing_output_not_overwritten(self):
        res1 = self._result([self.img_a, self.img_b])
        first = res1["images"][0]["file_path"]
        first_bytes = open(first, "rb").read()
        # re-acquire the same source: must not clobber the previous artifact
        res2 = self._result([self.img_a, self.img_b])
        self.assertEqual(open(first, "rb").read(), first_bytes)


if __name__ == "__main__":
    unittest.main()
