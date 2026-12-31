import base64
import json
import socket
import unittest
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import vision_agent as agent


IMAGE = agent.JPEG_PREFIX + base64.b64encode(b"\xff\xd8\xffmock\xff\xd9").decode()
MEAL = {
    "name": "鸡肉饭", "calories": 528, "protein": 45.125, "fat": 12, "carbs": 60,
    "assumptions": "约一碗，实际用油量可能不同。",
}
SETTINGS = {"endpoint": "https://example.org/v1", "model": "mock", "api_key": "secret"}


def chat(text):
    return {"choices": [{"message": {"content": text}}]}


class EndpointTests(unittest.TestCase):
    def test_supported_endpoints(self):
        for base, expected in (
            ("https://example.org", "https://example.org/v1/chat/completions"),
            ("https://example.org/v1/", "https://example.org/v1/chat/completions"),
            ("https://example.org/api/chat/completions/", "https://example.org/api/chat/completions"),
            ("http://localhost:8000/v1", "http://localhost:8000/v1/chat/completions"),
            ("http://127.0.0.1:11434/v1/responses", "http://127.0.0.1:11434/v1/responses"),
            ("http://[::1]:8000/v1", "http://[::1]:8000/v1/chat/completions"),
        ):
            with self.subTest(base=base):
                self.assertEqual(agent.normalize_endpoint(base), expected)

    def test_invalid_or_unsafe_endpoints(self):
        for url in (
            None, "", "example.org", "file:///foo", "ftp://localhost", "http://example.org",
            "http://127.0.0.1.example.org", "http://localhost@remote.invalid", "http://[::1]bad",
            "https://user:secret@example.org", "https://example.org?key=secret",
            "https://example.org#secret", "https://example.org:70000", "https://[oops",
            "https://example.org/\nheader", "https://example.org\\other",
        ):
            with self.subTest(url=url), self.assertRaises(agent.VisionError) as exc:
                agent.normalize_endpoint(url)
            self.assertNotIn("secret", str(exc.exception))


class VisionTests(unittest.TestCase):
    def setUp(self):
        fake = patch("vision_agent.build_opener")
        self.opener = fake.start()
        self.addCleanup(fake.stop)
        self.open = self.opener.return_value.open

    def respond(self, envelope):
        self.open.return_value = BytesIO(json.dumps(envelope).encode())

    def analyze(self, **overrides):
        return agent.analyze(**{**SETTINGS, "image": IMAGE, **overrides})

    def test_chat_request_and_fenced_reply(self):
        self.respond(chat("```json\n" + json.dumps({**MEAL, "extra": "ignored"}) + "\n```"))
        result = self.analyze(note="半碗米饭")
        self.assertEqual(result, MEAL)
        json.dumps(result)
        request = self.open.call_args.args[0]
        self.assertEqual(request.full_url, SETTINGS["endpoint"] + "/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(self.open.call_args.kwargs["timeout"], agent.TIMEOUT)
        payload = json.loads(request.data)
        self.assertNotIn("secret", str(payload))
        self.assertEqual(payload["model"], "mock")
        system, user = payload["messages"]
        self.assertIn("assumptions", system["content"])
        self.assertIn("半碗米饭", user["content"][0]["text"])
        self.assertEqual(user["content"][1], {"type": "image_url", "image_url": {"url": IMAGE}})

    def test_responses_request_without_key(self):
        self.respond({"output": [
            {"type": "reasoning"},
            {"type": "message", "content": [{"type": "output_text", "text": json.dumps(MEAL)}]},
        ]})
        result = self.analyze(endpoint="http://localhost:8000/v1/responses", api_key="")
        self.assertEqual(result, MEAL)
        request = self.open.call_args.args[0]
        self.assertFalse(request.has_header("Authorization"))
        self.assertEqual(self.opener.call_args.args[1].proxies, {})
        payload = json.loads(request.data)
        self.assertFalse(payload["store"])
        self.assertIn("assumptions", payload["instructions"])
        self.assertEqual(payload["input"][0]["content"][1], {"type": "input_image", "image_url": IMAGE})

    def test_connection_uses_text_only(self):
        for suffix, reply in (("", chat("OK")), ("/responses", {"output_text": "OK"})):
            self.respond(reply)
            config = {**SETTINGS, "endpoint": SETTINGS["endpoint"] + suffix}
            self.assertIsNone(agent.check_connection(**config))
            payload = json.loads(self.open.call_args.args[0].data)
            text = payload["input"] if suffix else payload["messages"][0]["content"]
            self.assertIn("OK", text)
            self.assertNotIn("image", str(payload))

    def test_invalid_inputs_never_sent(self):
        for args in (
            {"image": None}, {"image": "https://example.org/photo.jpg"},
            {"image": agent.JPEG_PREFIX + "%%%%"}, {"image": agent.JPEG_PREFIX + "YWJj"},
            {"image": agent.JPEG_PREFIX + "A" * (4 * 1024 * 1024 + 4)},
            {"model": ""}, {"api_key": "secret\r\nX: 1"}, {"note": "x" * 501},
        ):
            with self.subTest(field=next(iter(args))), self.assertRaises(agent.VisionError):
                self.analyze(**args)
        self.open.assert_not_called()

    def test_model_must_return_valid_meal(self):
        for change in (
            {"calories": -1}, {"protein": True}, {"carbs": "45"}, {"fat": 0.0001},
            {"protein": float("nan")}, {"fat": float("inf")}, {"carbs": 1_000_000_001},
            {"name": ""}, {"name": "x" * 81}, {"name": "bad\nname"}, {"assumptions": None},
            {"assumptions": "   "}, {"assumptions": "份" * 301},
        ):
            self.respond(chat(json.dumps({**MEAL, **change})))
            with self.subTest(change=change), self.assertRaises(agent.VisionError):
                self.analyze()
        self.respond(chat('{"food":false}'))
        with self.assertRaisesRegex(agent.VisionError, "未识别"):
            self.analyze()

    def test_valid_totals_are_usable_even_if_agent_answers_in_english(self):
        meal = {**MEAL, "assumptions": "One small bowl. Added oil may vary."}
        self.respond(chat(json.dumps(meal)))
        self.assertEqual(self.analyze(), meal)

    def test_malformed_or_empty_responses(self):
        for reply in (None, {}, {"choices": []}, {"error": "secret"}, chat(None), chat(""),
                      chat("secret"), chat("[]"), chat("{}")):
            self.respond(reply)
            with self.subTest(reply=reply), self.assertRaises(agent.VisionError) as exc:
                self.analyze()
            self.assertNotIn("secret", str(exc.exception))
        for body in (b"\xff", b"bad JSON", b" " * (agent.MAX_RESPONSE_BYTES + 1)):
            self.open.return_value = BytesIO(body)
            with self.assertRaises(agent.VisionError):
                self.analyze()

    def test_request_failures_are_safe(self):
        for code in (301, 307, 400, 401, 403, 404, 429, 500):
            self.open.side_effect = HTTPError("secret", code, "secret", {}, BytesIO(b"secret"))
            with self.subTest(code=code), self.assertRaises(agent.VisionError) as exc:
                self.analyze()
            self.assertNotIn("secret", str(exc.exception))
        for error in (socket.timeout("secret"), URLError(socket.timeout("secret")), URLError("secret")):
            self.open.side_effect = error
            with self.assertRaises(agent.VisionError) as exc:
                self.analyze()
            self.assertNotIn("secret", str(exc.exception))

    def test_no_redirects(self):
        self.respond(chat("OK"))
        agent.check_connection(**SETTINGS)
        handler = self.opener.call_args.args[0]()
        self.assertIsNone(handler.redirect_request(None, None, 302, "", {}, "https://example.org/redirect"))
