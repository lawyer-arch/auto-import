"""Уведомление о заявке в Telegram и на почту. Заявка уже сохранена, поэтому сбой отправки её не теряет."""
import logging, os, smtplib
from email.message import EmailMessage

import httpx

log = logging.getLogger("notify")
logging.getLogger("httpx").setLevel(logging.WARNING)  # на INFO httpx пишет адрес вместе с ключом бота


def send(oid, o):
    text = "\n".join(x for x in (f"Заявка №{oid} ({o['kind']})", f"Имя: {o['name'] or '—'}", f"Телефон: {o['phone']}",
                                 o["comment"], o["lot_id"] and f"Машина: {o['lot_id']}", o["page"] and f"Страница: {o['page']}") if x)
    token, chat = os.getenv("TELEGRAM_TOKEN"), os.getenv("TELEGRAM_CHAT")
    if token and chat:
        try:
            r = httpx.post(f"https://api.telegram.org/bot{token}/sendMessage", json={"chat_id": chat, "text": text}, timeout=15)
            if r.status_code != 200:
                log.error("заявка %s: Telegram ответил %s", oid, r.status_code)
        except httpx.HTTPError as e:  # текст исключения не пишем: в адресе ключ бота
            log.error("заявка %s: Telegram недоступен (%s)", oid, type(e).__name__)
    host, to = os.getenv("SMTP_HOST"), os.getenv("ORDERS_EMAIL")
    if host and to:
        try:
            m = EmailMessage()
            m["Subject"], m["From"], m["To"] = f"Заявка №{oid} с сайта", os.getenv("SMTP_USER", to), to
            m.set_content(text)
            with smtplib.SMTP_SSL(host, int(os.getenv("SMTP_PORT", "465")), timeout=20) as s:
                if os.getenv("SMTP_USER"):
                    s.login(os.environ["SMTP_USER"], os.getenv("SMTP_PASSWORD", ""))
                s.send_message(m)
        except (OSError, smtplib.SMTPException) as e:
            log.error("заявка %s: почта не ушла (%s)", oid, type(e).__name__)
