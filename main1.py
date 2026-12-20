# bot.py — только стандартная библиотека, 0 pip install
import os
import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import URLError

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]

PORT = int(os.environ.get("PORT", 8080))
API = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def send_message(text: str, chat_id: str | None = None) -> None:
    body = json.dumps({
        "chat_id": chat_id or CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }).encode()
    req = Request(API, data=body, headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read())
    if not data.get("ok"):
        raise RuntimeError(f"Telegram error: {data}")


class Handler(BaseHTTPRequestHandler):
    def _reply(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/health":
            self._reply(200, {"ok": True})
        else:
            self._reply(404, {"ok": False})

    def do_POST(self):
        if not self.path.startswith("/webhook/"):
            return self._reply(404, {"ok": False})
        if self.path.rsplit("/", 1)[-1] != WEBHOOK_SECRET:
            return self._reply(403, {"ok": False, "error": "forbidden"})

        length = int(self.headers.get("Content-Length", 0))
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._reply(400, {"ok": False, "error": "bad json"})

        text = data.get("text") or data.get("message") or "На почту отправлено новое уведомление из формы на сайте"
        try:
            send_message(text, data.get("chat_id"))
            self._reply(200, {"ok": True})
        except (URLError, RuntimeError) as e:
            logging.exception("send failed")
            self._reply(500, {"ok": False, "error": str(e)})

    def log_message(self, fmt, *args):  # глушим дефолтные логи
        logging.info("%s - %s", self.address_string(), fmt % args)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()