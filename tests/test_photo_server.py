import json
import os
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing, redirect_stderr
from datetime import date
from http.client import HTTPConnection
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import photo_server
import vision_agent


ENDPOINT = "https://provider.example/v1"
SETTINGS = {"endpoint": ENDPOINT, "model": "example", "apiKey": "", "useEnvKey": True}
MEAL = {
    "name": "豆腐面", "date": "2026-04-12", "calories": 381.125,
    "protein": 25, "fat": "10.002", "carbs": 45,
}


class PhotoServerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "test.db"
        env = patch.dict(os.environ, MACRO_AGENT_ENDPOINT=ENDPOINT,
                         MACRO_AGENT_MODEL="example", MACRO_AGENT_KEY="private-key")
        env.start()
        self.addCleanup(env.stop)
        self.server = photo_server.create_server(self.db, port=0)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.headers = {
            "Origin": f"http://127.0.0.1:{self.server.server_port}",
            "X-Macro-Tracker": "1", "Content-Type": "application/json; charset=utf-8",
        }

    def request(self, path, data=None, *, status=200, headers=None, method=None):
        body = data if data is None or isinstance(data, bytes) else json.dumps(data).encode()
        if method is None:
            method = "GET" if body is None else "POST"
        if headers is None:
            headers = self.headers if method == "POST" else {}
        with closing(HTTPConnection(*self.server.server_address, timeout=3)) as client:
            client.request(method, path, body=body, headers=headers)
            response = client.getresponse()
            content = response.read()
            self.assertEqual(response.status, status)
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertNotIn(b"private-key", content)
            if response.headers.get_content_type() == "text/html":
                return content, response.headers
            result = json.loads(content)
            if status >= 400:
                self.assertTrue(result["error"])
            return result

    def test_only_serves_page_and_safe_config_on_loopback(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        content, headers = self.request("/")
        self.assertEqual(content, photo_server.PAGE.read_bytes())
        csp = headers["Content-Security-Policy"]
        self.assertIn("connect-src 'self'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertIn("camera=(self)", headers["Permissions-Policy"])
        self.request("/photo_server.py", status=404)
        self.assertEqual(self.request("/api/config"), {
            "endpoint": ENDPOINT, "model": "example", "hasKey": True,
            "today": date.today().isoformat(),
        })
        for var in ("MACRO_AGENT_ENDPOINT", "MACRO_AGENT_MODEL", "MACRO_AGENT_KEY"):
            del os.environ[var]
        self.assertEqual(self.request("/api/config"), {
            "endpoint": "https://api.openai.com/v1", "model": "gpt-4.1-mini",
            "hasKey": False, "today": date.today().isoformat(),
        })

    def test_bad_preset_url_is_not_sent_to_browser(self):
        os.environ["MACRO_AGENT_ENDPOINT"] = "https://provider.example/v1?key=private-key"
        self.request("/api/config", status=400)

    @patch("vision_agent.check_connection")
    def test_env_key_requires_opt_in_and_exact_endpoint(self, check):
        self.assertEqual(self.request("/api/check", SETTINGS), {"ok": True})
        check.assert_called_once_with(endpoint=ENDPOINT, model="example", api_key="private-key")
        other = "https://other.example/v1"
        check.reset_mock()
        self.request("/api/check", dict(SETTINGS, endpoint=other), status=403)
        self.request("/api/check", dict(SETTINGS, endpoint=ENDPOINT + "/"), status=403)
        self.request("/api/check", dict(SETTINGS, useEnvKey=1), status=400)
        del os.environ["MACRO_AGENT_KEY"]
        self.request("/api/check", SETTINGS, status=400)
        check.assert_not_called()

    @patch("vision_agent.check_connection")
    def test_manual_key_or_no_key_never_falls_back_to_environment(self, check):
        endpoint = "http://127.0.0.1:1234/v1"
        self.request("/api/check", {"endpoint": endpoint, "model": "local"})
        check.assert_called_once_with(endpoint=endpoint, model="local", api_key="")
        self.request("/api/check", dict(SETTINGS, useEnvKey=False, apiKey="manual"))
        check.assert_called_with(endpoint=ENDPOINT, model="example", api_key="manual")

    @patch("vision_agent.analyze")
    def test_review_before_saving_and_store_only_meal_fields(self, analyze):
        estimate = dict(MEAL, assumptions="小份")
        del estimate["date"]
        analyze.return_value = estimate
        photo = {"image": "data:image/jpeg;base64,/9j/", "note": "private-note"}
        self.assertEqual(self.request("/api/analyze", {**SETTINGS, **photo}), estimate)
        analyze.assert_called_once_with(
            endpoint=ENDPOINT, model="example", api_key="private-key", **photo
        )
        self.assertFalse(self.db.exists())
        saved = self.request("/api/meals", {**MEAL, **SETTINGS, **photo, "name": " 修订餐 "})
        self.assertEqual(saved, {"id": 1, "date": MEAL["date"], "name": "修订餐", "calories": 381.125})
        with closing(sqlite3.connect(self.db)) as db:
            rows = db.execute("SELECT * FROM meals").fetchall()
        self.assertEqual(rows, [(1, MEAL["date"], "修订餐", 25000, 10002, 45000, 381125)])
        for field in ("private-key", photo["image"], photo["note"]):
            self.assertNotIn(field.encode(), self.db.read_bytes())

    @patch("vision_agent.analyze")
    def test_model_cannot_reflect_environment_key_to_browser(self, analyze):
        analyze.return_value = dict(MEAL, assumptions="private-key")
        self.request("/api/analyze", dict(SETTINGS, image="data:image/jpeg;base64,/9j/"),
                     status=400)
        self.assertFalse(self.db.exists())

    @patch("vision_agent.analyze")
    def test_untrusted_origins_and_malformed_bodies_do_not_reach_model(self, analyze):
        for field in ("Origin", "X-Macro-Tracker", "Content-Type"):
            headers = self.headers.copy()
            del headers[field]
            self.request("/api/analyze", SETTINGS, headers=headers,
                         status=415 if field == "Content-Type" else 403)
        for field, value in (("Host", "other.example"), ("Origin", "null"),
                             ("Origin", "https://other.example"), ("X-Macro-Tracker", "0")):
            self.request("/api/analyze", SETTINGS, headers={**self.headers, field: value}, status=403)
        self.request("/api/config", headers={"Host": "other.example"}, status=403)
        self.request("/api/analyze", method="OPTIONS", status=501)
        self.request("/api/analyze", SETTINGS,
                     headers={**self.headers, "Content-Type": "text/plain"}, status=415)
        self.request("/api/analyze", b"", headers={
            **self.headers, "Content-Length": str(photo_server.MAX_BODY + 1)
        }, status=413)
        for bad in ([], b"broken", b"\xff", {"useEnvKey": "true"}):
            self.request("/api/analyze", bad, status=400)
        analyze.assert_not_called()
        self.assertFalse(self.db.exists())

    def test_invalid_meal_does_not_create_database(self):
        for fields in ({"date": "2026-02-30"}, {"name": "   "}, {"fat": -1},
                       {"carbs": "1.0001"}, {"calories": None}, {"protein": True}):
            with self.subTest(fields=fields):
                self.request("/api/meals", {**MEAL, **fields}, status=400)
        self.assertFalse(self.db.exists())

    @patch("vision_agent.check_connection")
    def test_errors_and_logs_do_not_echo_secrets(self, check):
        with redirect_stderr(StringIO()) as log:
            check.side_effect = vision_agent.VisionError("无法连接服务。")
            result = self.request("/api/check", SETTINGS, status=400)
            self.assertEqual(result, {"error": "无法连接服务。"})
            check.side_effect = RuntimeError("private-key")
            self.request("/api/check", SETTINGS, status=500)
            self.request("/?private-key", status=404)
        self.assertEqual(log.getvalue(), "")
