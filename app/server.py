"""本机同源 HTTP 服务，只开放工作台静态资源、分析与复核接口。"""

import json
import os
import re
import socket
import sys
import threading
import traceback
import webbrowser
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from . import BASE, reviews, service, vision

INFO = json.loads((BASE / "edition.json").read_text(encoding="utf-8"))
PORT = int(os.getenv("SENTINEL_TEST_PORT", "19003"))
EDITION = "sentinel03-stills-v1"
WEB = BASE / "web"
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".woff2": "font/woff2",
    ".svg": "image/svg+xml",
}
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; connect-src 'self'; frame-src 'none'; "
    "frame-ancestors 'self' http://127.0.0.1:19000; "
    "object-src 'none'; base-uri 'none'; form-action 'self'"
)


class LocalServer(ThreadingHTTPServer):
    # Windows 的 SO_REUSEADDR 可能导致两份程序同时绑定同一个本机端口。
    allow_reuse_address = os.name != "nt"

    def __init__(self, port):
        super().__init__(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.server_port}"
        self.sessions = service.Sessions()

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Handler(BaseHTTPRequestHandler):
    timeout = 30
    server_version = "Sentinel03"
    sys_version = ""

    def _respond(self, body, mime="application/json; charset=utf-8", status=200):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Sentinel-App", EDITION)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        self.end_headers()
        self.wfile.write(body)

    def _read(self):
        length = self.headers.get("Content-Length", "")
        if not (re.fullmatch(r"[0-9]{1,9}", length) and 0 < int(length) <= vision.MAX_BYTES):
            raise ValueError("请求内容不能为空，单次请求上限为 20 MB。")
        body = self.rfile.read(int(length))
        if len(body) != int(length):
            raise ValueError("请求内容不完整，请重试。")
        return body

    def _json(self):
        raw = self._read()
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            raise ValueError("请提供有效的 JSON 数据。") from None
        if not isinstance(data, dict):
            raise ValueError("请提供 JSON 对象。")
        return data

    def _get(self, path):
        if path == "/api/info":
            return self._respond(INFO)
        if path == "/api/log":
            return self._respond(reviews.recent())
        photo = re.fullmatch(r"/api/photo/([0-9]{1,18})", path)
        if photo:
            return self._respond(reviews.photo(int(photo[1])), "image/jpeg")
        if re.fullmatch(r"/[a-zA-Z0-9_.-]*", path):
            file = WEB / (path[1:] or "index.html")
            mime = TYPES.get(file.suffix.lower())
            if mime and file.is_file() and file.resolve().parent == WEB.resolve():
                return self._respond(file.read_bytes(), mime)
        raise FileNotFoundError

    def _post(self, path):
        if self.headers.get("X-Sentinel") != "1":
            return self._respond({"error": "需要本地应用请求。"}, status=403)
        if path == "/api/new":
            return self._respond(self.server.sessions.create(self._json()))
        if path == "/api/record":
            return self._respond(reviews.record(self._json()))
        frame = re.fullmatch(r"/api/frame/([0-9a-f]{32})/([0-9]{1,6})", path)
        if frame:
            return self._respond(self.server.sessions.frame(frame[1], int(frame[2]), self._read()))
        raise FileNotFoundError

    def _dispatch(self, handler):
        url = self.server.url
        if self.headers.get("Host") != url[7:] or self.headers.get("Origin", url) != url:
            return self._respond({"error": "仅限本机同源访问。"}, status=403)
        try:
            handler(unquote(urlsplit(self.path).path))
        except (ConnectionError, TimeoutError):
            pass
        except FileNotFoundError:
            self._respond({"error": "未找到对应资源。"}, status=404)
        except ValueError as exc:
            self._respond({"error": str(exc)[:170] or "输入内容有误。"}, status=400)
        except Exception:
            traceback.print_exc()
            self._respond({"error": "处理未完成，请核对图片、模型文件与本地控制台。"}, status=500)

    def do_GET(self):
        self._dispatch(self._get)

    def do_POST(self):
        self._dispatch(self._post)

    def log_message(self, *args):
        # 不在控制台写入点位、截图或其他请求内容。
        pass


def _running_here(port):
    """直连回环地址，仅在标识及完整配置都相符时复用；不跟随跳转。"""
    connection = HTTPConnection("127.0.0.1", port, timeout=1.5)
    try:
        connection.request("GET", "/api/info")
        response = connection.getresponse()
        return (
            response.status == 200
            and response.getheader("X-Sentinel-App") == EDITION
            and response.getheader("Content-Type") == "application/json; charset=utf-8"
            and json.loads(response.read(8192)) == INFO
        )
    except (OSError, HTTPException, ValueError, RecursionError):
        return False
    finally:
        connection.close()


def main():
    open_browser = "--no-browser" not in sys.argv
    try:
        server = LocalServer(PORT)
    except OSError:
        if open_browser and _running_here(PORT):
            url = f"http://127.0.0.1:{PORT}"
            print("工作台已启动：", url, flush=True)
            webbrowser.open(url)
            return
        raise SystemExit(f"本机端口 {PORT} 不可用，请检查是否已启动工作台或被其他程序占用。") from None
    with server as http:
        reviews.initialize()
        print("Sentinel", INFO["id"], http.url, flush=True)
        if open_browser:
            threading.Timer(0.6, webbrowser.open, args=(http.url,)).start()
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
