"""Hermetic regression tests for production refresh safety; no SEC/Cloudflare calls."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class BuildGuardTests(unittest.TestCase):
    def run_guard(self, strict, fail="", skip=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copy(ROOT / "build.sh", root / "build.sh")
            (root / "data").mkdir()
            (root / "data" / "sentinel").write_text("committed")
            (root / "bin").mkdir()
            shim = root / "bin" / "python3"
            shim.write_text("""#!/bin/bash
set -eu
if [[ "$1" == "-m" ]]; then exit 0; fi
echo "$1 ${DATASET:-tsx}" >> calls
if [[ "$1" == "pipeline/fetch_edgar.py" ]]; then
    echo refreshed > data/sentinel
    if [[ "${FAIL:-}" == "${DATASET:-tsx}-fetch" ]]; then exit 1; fi
elif [[ "$1" == "pipeline/parse.py" && "${FAIL:-}" == "${DATASET:-tsx}-parse" ]]; then
    exit 1
elif [[ "$1" == "pipeline/bigpayers.py" && "${FAIL:-}" == "bigpayers" ]]; then
    exit 1
elif [[ "$1" == "site/build.py" ]]; then
    if [[ "${FAIL:-}" == "site" && "$(cat data/sentinel)" == "refreshed" ]]; then exit 1; fi
    echo "$(cat data/sentinel)" > output
fi
""")
            shim.chmod(0o755)
            env = {**os.environ, "PATH": f"{root / 'bin'}:{os.environ['PATH']}",
                   "REQUIRE_FRESH_DATA": str(int(strict)), "FAIL": fail}
            env.pop("SKIP_FETCH", None)
            if skip:
                env["SKIP_FETCH"] = "1"
            res = subprocess.run(["bash", "build.sh"], cwd=root, env=env, capture_output=True, text=True)
            result = (root / "output").read_text().strip() if (root / "output").exists() else None
            state = (root / "data" / "sentinel").read_text().strip()
            return res.returncode, result, state, res.stderr

    def test_success_builds_refreshed_data(self):
        self.assertEqual(self.run_guard(True)[:3], (0, "refreshed", "refreshed"))

    def test_each_production_failure_stops_before_fallback(self):
        for stage in ("tsx-fetch", "us-fetch", "tsx-parse", "us-parse", "bigpayers", "site"):
            with self.subTest(stage=stage):
                status, output, state, error = self.run_guard(True, fail=stage)
                self.assertNotEqual(status, 0)
                self.assertIsNone(output)
                self.assertEqual(state, "committed")
                self.assertIn("refusing production", error)

    def test_skip_fetch_rejected_in_production(self):
        status, output, state, _ = self.run_guard(True, skip=True)
        self.assertNotEqual(status, 0)
        self.assertIsNone(output)
        self.assertEqual(state, "committed")

    def test_local_fallback_preserved(self):
        for stage in ("tsx-fetch", "site"):
            with self.subTest(stage=stage):
                self.assertEqual(self.run_guard(False, fail=stage)[:3], (0, "committed", "committed"))


class FetchGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Import into a scratch root so the fetch module never creates real cache folders.
        cls.temp = tempfile.TemporaryDirectory()
        local = Path(cls.temp.name)
        (local / "data").mkdir()
        (local / "pipeline").mkdir()
        fake = local / "pipeline" / "fetch_edgar.py"
        shutil.copy(ROOT / "pipeline" / "fetch_edgar.py", fake)
        spec = importlib.util.spec_from_file_location("guard_fetch", fake)
        cls.fetch = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.fetch)
        cls.fetch.PFX = ""
        (local / "data" / "universe.json").write_text(json.dumps([{"ticker": "TEST", "cik": 42}]))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_malformed_or_incomplete_search_rejected(self):
        for payload in ({}, {"hits": {"hits": []}, "timed_out": True},
                        {"hits": {"hits": []}, "_shards": {"failed": 1}}):
            with self.subTest(payload=payload), patch.object(self.fetch, "STRICT", True), patch.object(
                self.fetch, "get", return_value=json.dumps(payload).encode()
            ):
                with self.assertRaises(RuntimeError):
                    self.fetch.search(42, "dividend")

    def test_valid_empty_search_allowed(self):
        with patch.object(self.fetch, "STRICT", True), patch.object(
            self.fetch, "get", return_value=b'{"hits":{"hits":[]}}'
        ):
            self.assertEqual(self.fetch.search(42, "dividend"), [])

    def test_search_error_and_empty_manifest_fail_closed(self):
        with patch.object(self.fetch, "STRICT", True), contextlib.redirect_stderr(io.StringIO()):
            with patch.object(self.fetch, "search", side_effect=OSError("network unavailable")):
                with self.assertRaises(OSError):
                    self.fetch.main()
            with patch.object(self.fetch, "search", return_value=[]), contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(RuntimeError, "empty manifest"):
                    self.fetch.main()

    def test_document_download_error_fails_closed(self):
        hits = [{"_id": "000042-00-000001:file.htm", "_source": {
            "file_date": "2026-12-01", "ciks": [42], "form": "6-K"}}]
        with patch.object(self.fetch, "STRICT", True), patch.object(
            self.fetch, "search", return_value=hits
        ), patch.object(self.fetch, "get", side_effect=OSError("download unavailable")), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(OSError):
                self.fetch.main()


class ParseGuardTests(unittest.TestCase):
    def test_missing_manifest_document_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            local = Path(directory)
            (local / "data").mkdir()
            (local / "pipeline").mkdir()
            fake = local / "pipeline" / "parse.py"
            shutil.copy(ROOT / "pipeline" / "parse.py", fake)
            spec = importlib.util.spec_from_file_location("guard_parse", fake)
            parser = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(parser)
            parser.PFX = ""
            (local / "data" / "manifest.json").write_text(json.dumps([{"cache": "missing"}]))
            (local / "data" / "universe.json").write_text("[]")
            with patch.object(parser, "STRICT", True):
                with self.assertRaises(FileNotFoundError):
                    parser.main()


if __name__ == "__main__":
    unittest.main()
