"""Reproduce the commands used by a reviewer in a clean checkout."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import pgserver
import psycopg


class PipelineTests(unittest.TestCase):
    def test_empty_database_and_repeat(self):
        pg = self.enterContext(tempfile.TemporaryDirectory(prefix="pg", dir="/tmp"))
        server = pgserver.get_server(Path(pg).resolve())
        self.addCleanup(server.cleanup)
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(tmp) / ("long project name " * 7).strip()
        root.mkdir()
        for folder in ("src", "migrations", "data/processed"):
            shutil.copytree(folder, root / folder, ignore=shutil.ignore_patterns("__pycache__"))
        for filename in ("Makefile", "alembic.ini"):
            shutil.copy(filename, root)
        raw = root / "data/raw"
        raw.mkdir()
        for path in Path("data/raw").glob("*.csv"):
            shutil.copy(path, raw)
        env = dict(os.environ, DATABASE_URL=server.get_uri())
        for _ in range(2):
            result = subprocess.run(["make", "pipeline", f"PY={sys.executable}"], cwd=root,
                                    env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = root / "data/reports"
            data = json.loads((report / "analytics/dashboard.json").read_text(encoding="utf-8"))
            total = sum(row["records"] for row in data["sources"])
            html = (report / "dashboard.html").read_text(encoding="utf-8")
            payload = json.loads(html.split("const D=", 1)[1].split(";\nconst $=", 1)[0])
            self.assertEqual(len(payload["schema"]), 21)
            self.assertIn([["batch_id", "row_no"], "import_rows", ["batch_id", "row_no"]],
                          payload["schema"]["quality_checks"]["refs"])
            self.assertEqual(set(payload["hardware"]), {"cpu", "cores", "ram_gib", "system"})
            self.assertTrue(payload["parseBench"])
            modes = {r["mode"] for r in payload["performance"] if int(r["cards"]) == total}
            self.assertEqual(modes, {"index", "append", "full"})
            self.assertTrue((root / "build/predictions/points.csv").stat().st_size > 20)
            with psycopg.connect(server.get_uri()) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM import_rows").fetchone()[0], total)
                self.assertEqual(db.execute("SELECT count(*) FROM experiments").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT count(*) FROM component_comparisons").fetchone()[0],
                                 len(data["comparisons"]))
