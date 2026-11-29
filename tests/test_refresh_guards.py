"""Offline regression checks using a disposable public directory and synthetic inputs."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_key
import fetch_snapshot as fs


class KeyGuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "scripts").mkdir()
        for name in ("verify_no_key.sh", "verify_no_key.py", "check_key.py"):
            shutil.copyfile(ROOT / "scripts" / name, self.root / "scripts" / name)
        (self.root / "public/data").mkdir(parents=True)
        self.artifact = self.root / "public/data/test output.json"
        self.key = "synthetic-only/+=="

    def scan(self, key=None, *, required=True):
        env = {"PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1"}
        if key is not None:
            env["DATA_GO_KR_SERVICE_KEY"] = key
        command = ["bash", str(self.root / "scripts/verify_no_key.sh")]
        if required:
            command.append("--require-env-key")
        proc = subprocess.run(command, env=env, capture_output=True, text=True, timeout=15)
        for value in (self.key, quote(self.key, safe="")):
            self.assertNotIn(value, proc.stdout + proc.stderr)
        return proc.returncode

    def test_env_scan_raw_and_encoded_even_in_data(self):
        self.artifact.write_text("ordinary public data")
        self.assertEqual(self.scan(self.key), 0)
        for value in (self.key, quote(self.key, safe="")):
            with self.subTest(encoded=value != self.key):
                self.artifact.write_text(value)
                self.assertEqual(self.scan(self.key), 1)

    def test_required_input_and_optional_local_behavior(self):
        self.assertEqual(self.scan(required=False), 0)
        (self.root / ".env").write_text("DATA_GO_KR_SERVICE_KEY=" + self.key)
        for key in (None, "", "  ", "여기에입력"):
            self.assertEqual(self.scan(key), 1)
        self.artifact.write_text(self.key)
        self.assertEqual(self.scan(required=False), 1)


class SnapshotGuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.public = root / "public"
        self.data = root / "data"
        self.public.mkdir()
        self.data.mkdir()
        self.fixture = root / "fixture.json"
        self.pages = json.loads((ROOT / "tests/fixtures/sample_raw.json").read_text())
        self.previous = {self.public / name: b'{"services": []}' for name in
                         ("snapshot.json", "meta.json", "changes.json")}
        self.previous[self.data / "snapshot.prev.json"] = b'{"older": true}'
        for path, content in self.previous.items():
            path.write_bytes(content)

    def collect(self):
        self.fixture.write_text(json.dumps(self.pages))
        with patch.object(fs, "PUBLIC_DATA_DIR", str(self.public)), patch.object(fs, "DATA_DIR", str(self.data)):
            with contextlib.redirect_stdout(io.StringIO()):
                return fs.run(str(self.fixture))

    def assert_preserved(self):
        self.assertEqual(self.collect(), 1)
        for path, expected in self.previous.items():
            self.assertEqual(path.read_bytes(), expected)

    def test_live_pagination_rejects_empty_page_before_total(self):
        responses = [(dict(totalCount="2", data=[{"서비스ID": "test"}]), 200),
                     (dict(totalCount="2", data=[]), 200)]
        with patch.object(fs, "http_get_json", side_effect=responses) as request:
            pages, error, _ = fs.fetch_all_pages("https://example.invalid/", "dummy", None, per_page=1)
        self.assertIsNone(pages)
        self.assertEqual(error, {"msg": "COUNT_MISMATCH"})
        self.assertEqual(request.call_count, 2)

    def test_endpoint_reporting_zero_is_complete(self):
        self.pages["supportConditions"] = [{"totalCount": 0, "data": []}]
        self.assertEqual(self.collect(), 0)

    def test_short_detail_page_does_not_publish(self):
        page = self.pages["serviceDetail"][0]
        page["data"] = page["data"][:-1]
        self.pages["serviceDetail"].append({"totalCount": page["totalCount"], "data": []})
        self.assert_preserved()

    def test_missing_detail_field_on_last_record(self):
        self.pages["serviceDetail"][0]["data"][-1].pop("온라인신청사이트URL")
        self.assert_preserved()

    def test_missing_condition_fields(self):
        row = self.pages["supportConditions"][0]["data"][-1]
        self.pages["supportConditions"][0]["data"][-1] = {"서비스ID": row["서비스ID"]}
        self.assert_preserved()

    def test_missing_total_and_duplicate_id(self):
        page = self.pages["supportConditions"][0]
        total = page.pop("totalCount")
        self.assert_preserved()
        page["totalCount"] = total
        page["data"][-1]["서비스ID"] = page["data"][0]["서비스ID"]
        self.assert_preserved()

    def test_valid_independent_totals_and_optional_join(self):
        page = self.pages["supportConditions"][0]
        rows = page["data"][:2]
        self.pages["supportConditions"] = [{"totalCount": "2", "data": [r]} for r in rows]
        self.assertEqual(self.collect(), 0)
        services = json.loads((self.public / "snapshot.json").read_text())["services"]
        self.assertGreater(len(services), len(rows))
        self.assertTrue(any(not record["cond"] for record in services))


class DiagnosticTests(unittest.TestCase):
    def test_response_text_and_field_names_stay_out_of_output(self):
        for body, success in ((b'{"data":[{"synthetic-private":1}]}', True),
                              (b'{"code":"-4","msg":"synthetic-private"}', False),
                              (b"synthetic-private invalid JSON", False)):
            response = io.BytesIO(body)
            response.status = 200
            output = io.StringIO()
            with patch.object(check_key.urllib.request, "urlopen", return_value=response):
                with contextlib.redirect_stdout(output):
                    self.assertEqual(check_key.attempt("query-decoded", "https://example.invalid/"), success)
            self.assertNotIn("synthetic-private", output.getvalue())

