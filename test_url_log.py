import http.server
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

import url_log


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json" if "api" in self.path else "text/html")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


class UrlLogTests(unittest.TestCase):
    def test_requests_are_logged_and_summarised(self):
        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"
        with tempfile.TemporaryDirectory() as directory:
            wave = Path(directory) / "wave_x"
            wave.mkdir()
            env = {"MENUTRACKER_SCRIPT": "36_BillsPlace.py", "MENUTRACKER_COLLECTION": str(wave)}
            with patch.dict(os.environ, env):
                url_log.install()
                requests.get(f"{base}/menu?x=1")
                requests.get(f"{base}/api/item/101")
                requests.get(f"{base}/api/item/202")
            rows = url_log.build_csv(wave).splitlines()
        server.shutdown()
        self.assertEqual("food chain id,food chain name,URL,returned type,collection wave", rows[0])
        self.assertIn(f"36,Bills Place,{base}/api/item/{{id}},JSON,wave_x", rows)
        self.assertIn(f"36,Bills Place,{base}/menu,HTML,wave_x", rows)
        self.assertEqual(3, len(rows))

    def test_nothing_logged_without_a_script_name(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"MENUTRACKER_COLLECTION": directory}, clear=False):
                os.environ.pop("MENUTRACKER_SCRIPT", None)
                url_log._record("http://x", 200, "text/html")
            self.assertFalse((Path(directory) / url_log.LOG_NAME).exists())


if __name__ == "__main__":
    unittest.main()
