"""Loopback-only web UI for reviewing photo estimates and saving confirmed meals."""

import argparse
import json
import os
import sqlite3
from contextlib import closing
from datetime import date
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import macro_tracker
import vision_agent


MAX_BODY = 9 * 1024 * 1024 // 2  # A 3 MiB JPEG grows to 4 MiB in Base64.
PAGE = Path(__file__).with_name("photo.html")
CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


class RequestError(Exception):
    """A safe, user-facing validation failure."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def config():
    endpoint = (os.environ.get("MACRO_AGENT_ENDPOINT") or "https://api.openai.com/v1").strip()
    # Do not expose an invalid endpoint containing credentials to the browser.
    vision_agent.normalize_endpoint(endpoint)
    return {
        "endpoint": endpoint,
        "model": os.environ.get("MACRO_AGENT_MODEL") or "gpt-4.1-mini",
        "hasKey": bool(os.environ.get("MACRO_AGENT_KEY")),
        "today": date.today().isoformat(),
    }


def text_field(data, field, default=None):
    value = data.get(field, default)
    if not isinstance(value, str):
        raise RequestError("请检查必填项和输入格式。")
    return value


def model_request(path, data):
    endpoint = text_field(data, "endpoint")
    model = text_field(data, "model")
    use_env = data.get("useEnvKey", False)
    if not isinstance(use_env, bool):
        raise RequestError("请选择是否使用环境密钥。")
    if use_env:
        if endpoint != config()["endpoint"]:
            raise RequestError("环境密钥只能用于预设的服务地址。", 403)
        key = os.environ.get("MACRO_AGENT_KEY")
        if not key:
            raise RequestError("未配置环境密钥，请检查服务设置。")
    else:
        key = text_field(data, "apiKey", "")

    options = dict(endpoint=endpoint, model=model, api_key=key)
    if path == "/api/check":
        vision_agent.check_connection(**options)
        return {"ok": True}
    estimate = vision_agent.analyze(
        **options, image=text_field(data, "image"), note=text_field(data, "note", "")
    )
    key = key.strip()
    if key and any(key in estimate[field] for field in ("name", "assumptions")):
        raise RequestError("模型响应包含密钥，已阻止显示和保存。")
    return estimate


def save_meal(db_path, data):
    # Only extract confirmed meal fields. Never persist the model request.
    try:
        name = macro_tracker.parse_name(text_field(data, "name"))
        day = macro_tracker.parse_date(text_field(data, "date"))
    except argparse.ArgumentTypeError:
        raise RequestError("请填写有效餐名和日期（YYYY-MM-DD）。") from None
    try:
        amounts = {key: macro_tracker.parse_amount(str(data.get(key)))
                   for key in macro_tracker.NUTRIENTS}
    except argparse.ArgumentTypeError:
        raise RequestError("请填写热量和三项营养素，数值应为非负数，最多三位小数。") from None

    args = argparse.Namespace(name=name, date=day, **amounts)
    with closing(sqlite3.connect(db_path)) as database, database:
        macro_tracker.initialize(database)
        meal_id, calories = macro_tracker.insert_meal(database, args)
    return {"id": meal_id, "date": day.isoformat(), "name": name,
            "calories": calories / macro_tracker.SCALE}


class PhotoHandler(BaseHTTPRequestHandler):
    timeout = 15

    def log_message(self, *args):
        # Even a malformed URL may contain a secret.
        pass

    def respond(self, status, content, mime="application/json"):
        if mime == "application/json":
            content = json.dumps(content, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(content)

    def send_error(self, code, message=None, explain=None):
        # Avoid echoing request text from the HTTP parser.
        self.respond(code, {"error": "请求格式或方法不受支持。"})

    def check_origin(self):
        if self.headers.get_all("Host") != [self.server.authority]:
            raise RequestError("请使用启动时显示的本机地址。", 403)
        origins = self.headers.get_all("Origin")
        if self.command == "POST" or origins:
            if origins != ["http://" + self.server.authority]:
                raise RequestError("只接受本机页面的同源请求。", 403)

    def read_json(self):
        if self.headers.get_all("X-Macro-Tracker") != ["1"]:
            raise RequestError("请从本机记录页面发起请求。", 403)
        if len(self.headers.get_all("Content-Type", [])) != 1 or (
            self.headers.get_content_type() != "application/json"
        ):
            raise RequestError("仅接受 JSON 数据。", 415)
        lengths = self.headers.get_all("Content-Length", [])
        if "Transfer-Encoding" in self.headers or len(lengths) != 1 or not lengths[0].isdecimal():
            raise RequestError("请求长度无效。")
        if len(lengths[0]) > 10 or int(lengths[0]) > MAX_BODY:
            raise RequestError("请求过大，请缩小照片后重试。", 413)
        length = int(lengths[0])
        body = self.rfile.read(length)
        if len(body) != length:
            raise RequestError("请求不完整，请重试。")
        try:
            data = json.loads(body.decode("utf-8"), parse_float=Decimal)
        except (ValueError, InvalidOperation, RecursionError):
            raise RequestError("无法读取 JSON 数据。") from None
        if not isinstance(data, dict):
            raise RequestError("请发送 JSON 对象。")
        return data

    def dispatch(self):
        self.check_origin()
        if self.command == "GET":
            if self.path == "/":
                return self.respond(200, PAGE.read_bytes(), "text/html")
            if self.path == "/api/config":
                return self.respond(200, config())
        else:
            data = self.read_json()
            if self.path == "/api/meals":
                result = save_meal(self.server.db_path, data)
            elif self.path in ("/api/check", "/api/analyze"):
                result = model_request(self.path, data)
            else:
                raise RequestError("找不到该接口。", 404)
            return self.respond(200, result)
        raise RequestError("找不到该页面或接口。", 404)

    def do_GET(self):
        try:
            self.dispatch()
        except RequestError as error:
            self.respond(error.status, {"error": str(error)})
        except vision_agent.VisionError as error:
            self.respond(400, {"error": str(error)})
        except sqlite3.Error:
            self.respond(500, {"error": "保存失败，请检查数据库路径和写入权限。"})
        except (BrokenPipeError, ConnectionResetError):
            pass  # The browser disconnected.
        except Exception:
            # Provider errors and local exceptions can include credentials and paths.
            self.respond(500, {"error": "本机服务处理失败，请检查配置后重试。"})

    do_POST = do_GET


def create_server(db_path, port=8765):
    server = ThreadingHTTPServer(("127.0.0.1", port), PhotoHandler)
    server.db_path = os.path.expanduser(db_path)
    server.authority = "127.0.0.1" + (f":{server.server_port}" if server.server_port != 80 else "")
    return server


def run(db_path, port=8765):
    if not PAGE.is_file():
        raise ValueError("找不到 photo.html，请将网页文件和程序放在同一目录。")
    config()  # Fail before starting if the configured URL cannot be used.
    with create_server(db_path, port) as server:
        print(f"http://{server.authority}/", flush=True)
        server.serve_forever()
