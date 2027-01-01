"""Локальная проверка CLI. Запуск: python3 cpp/quality/tests/http_test.py build/quality/quality_audit"""
import csv
import os
import subprocess
import sys
import tempfile
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

hits = Counter()
cases = {
    "/fail": (500, "SERVER_ERROR", 3),
    "/recover": (200, "RELEVANT_OK", 2),
    "/long": (503, "SERVER_ERROR", 1),
    "/denied": (403, "ACCESS_DENIED", 1),
    "/captcha": (200, "POSSIBLE_ANTI_BOT", 1),
    "/challenge": (503, "POSSIBLE_ANTI_BOT", 1),
    "/normal": (200, "RELEVANT_OK", 1),
    "/limit": (429, "RATE_LIMITED", 1),
    "/next": ("SKIPPED", "SKIPPED_RATE_LIMIT", 0),
}

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        hits[self.path] += 1
        status = cases[self.path][0]
        title = "Dental clinic"
        if self.path == "/recover" and hits[self.path] == 1:
            status, title = 500, "error"
        if self.path in ("/captcha", "/challenge"):
            title = "Just a moment..."
        self.send_response(status)
        if self.path == "/long":
            self.send_header("Retry-After", "60")
        self.end_headers()
        self.wfile.write(f'<title>{title}</title><form class="g-recaptcha"></form>'.encode())

with HTTPServer(("127.0.0.1", 0), Handler) as server, tempfile.TemporaryDirectory() as temp:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    source = Path(temp) / "cards.csv"
    with source.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow("название,собственный домен,адрес точки,город,график,услуги,URL,дата".split(","))
        for path in cases:
            writer.writerow(["Dental", "clinic.ru", "Дом 1", "Ставрополь", "9-17", "Лечение",
                             f"http://127.0.0.1:{server.server_port}{path}", "2026-11-30"])
    subprocess.run([sys.argv[1], source, temp, "--http"], env=dict(os.environ, NO_PROXY="*", no_proxy="*"),
                   check=True, timeout=30)
    server.shutdown()
    def read(name):
        with (Path(temp) / name).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    rows = read("quality_report.csv")
    assert len(rows) == len(cases)
    for row, (path, (status, verdict, count)) in zip(rows, cases.items()):
        assert (row["http_status"], row["content_verdict"], hits[path]) == (str(status), verdict, count), row
    assert rows[1]["page_title"] == "Dental clinic" and "500" in rows[1]["issues"]
    assert {r["url"] for r in read("errors_log.csv")} == {r["url"] for r in rows if not r["url"].endswith("/normal")}
    print("OK", len(rows))
