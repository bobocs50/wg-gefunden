"""A made-up Telegram on this computer. Nothing here ever reaches the real one."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = "123456789:" + "INVENTED-token-for-tests_" + "x" * 15


class FakeTelegram:
    def __init__(self):
        self.updates: list[list[dict]] = []  # one answer per getUpdates call
        self.sent: list[dict] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                _, bot, method = self.path.split("/")
                status, result = (200, fake.answer(method, body)) if bot == f"bot{TOKEN}" else (401, None)
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps({"ok": status == 200, "result": result}).encode())

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def answer(self, method: str, body: dict):
        if method == "getMe":
            return {"username": "invented_bot"}
        if method == "getUpdates":
            return self.updates.pop(0) if self.updates else []
        self.sent.append(body)
        return {}

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def message(chat_id: int, name: str, kind: str = "private") -> dict:
    return {"message": {"chat": {"id": chat_id, "type": kind, "first_name": name}}}
