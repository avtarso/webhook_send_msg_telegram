import os
import json
import logging
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from urllib.error import URLError

# BOT_TOKEN = os.environ["BOT_TOKEN"]
# CHAT_ID = os.environ["CHAT_ID"]
# WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]

PORT = int(os.environ.get("PORT", 8080))
API = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

# Значения по умолчанию, если поле не пришло или пустое
DEFAULT_FIELD_VALUE = "—"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def send_message(text: str) -> None:
    """Отправляет сообщение в Telegram."""
    body = json.dumps({
        "chat_id": CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }).encode()
    req = Request(API, data=body, headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read())
    if not data.get("ok"):
        raise RuntimeError(f"Telegram error: {data}")


def build_telegram_message(submission: dict) -> str:
    """
    Собирает текст сообщения для Telegram из данных формы Netlify.
    Использует HTML-форматирование, безопасно экранируя значения.
    """
    form_name = submission.get("form_name") or "Форма на сайте"
    data = submission.get("data") or {}

    # Собираем строки для каждого поля формы
    field_lines = []
    for key, value in data.items():
        # Пропускаем служебные поля, если они есть
        if key in ("form-name", "form_name"):
            continue
        # Безопасно экранируем значение для HTML
        safe_value = html.escape(str(value)) if value is not None else DEFAULT_FIELD_VALUE
        # Название поля можно сделать жирным
        field_lines.append(f"<b>{html.escape(key)}:</b> {safe_value}")

    # Если полей нет, выводим заглушку
    fields_block = "\n".join(field_lines) if field_lines else "Поля не переданы"

    # Собираем финальное сообщение
    message = (
        f"📬 <b>Новая заявка с сайта</b>\n"
        f"<b>Форма:</b> {html.escape(form_name)}\n"
        f"────────────────────\n"
        f"{fields_block}"
    )
    return message


class ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class Handler(BaseHTTPRequestHandler):
    def _reply(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _handle(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")

        # Проверка пути и секрета
        if not path.startswith("/webhook/"):
            return self._reply(404, {"ok": False, "error": "not found"})
        if path.rsplit("/", 1)[-1] != WEBHOOK_SECRET:
            return self._reply(403, {"ok": False, "error": "forbidden"})

        # Ожидаем только POST
        if method != "POST":
            return self._reply(405, {"ok": False, "error": "method not allowed"})

        # Читаем тело запроса
        length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(length) if length > 0 else b""

        if not raw_body:
            logging.warning("Empty body received")
            return self._reply(400, {"ok": False, "error": "empty body"})

        try:
            # Netlify присылает JSON
            submission_data = json.loads(raw_body)
        except json.JSONDecodeError as e:
            logging.error("Invalid JSON: %s", e)
            return self._reply(400, {"ok": False, "error": "bad json"})

        # Извлекаем данные о заявке.
        # Netlify может оборачивать данные в "payload", но иногда шлёт их "как есть".
        # Проверим оба варианта.
        if "payload" in submission_data and isinstance(submission_data["payload"], dict):
            submission = submission_data["payload"]
        else:
            submission = submission_data

        # Собираем и отправляем сообщение
        try:
            message_text = build_telegram_message(submission)
            send_message(message_text)
            logging.info("Message sent successfully for form: %s", submission.get("form_name"))
            self._reply(200, {"ok": True})
        except (URLError, RuntimeError) as e:
            logging.exception("Failed to send message")
            self._reply(500, {"ok": False, "error": str(e)})

    def do_POST(self):
        self._handle("POST")

    def do_GET(self):
        # Для Netlify используем только POST, но если очень нужно — можно вернуть 405
        self._reply(405, {"ok": False, "error": "method not allowed"})

    def log_message(self, fmt, *args):
        logging.info("%s - %s", self.address_string(), fmt % args)


if __name__ == "__main__":
    server = ReusableHTTPServer(("0.0.0.0", PORT), Handler)
    logging.info("Listening on 0.0.0.0:%s", PORT)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logging.info("Shutting down…")
    finally:
        server.server_close()