"""Blackjack Mini App uchun Telegram bot. Qo'shimcha kutubxona kerak emas (Python 3.8+)."""
import json
import os
import time
import urllib.request

TOKEN = os.environ.get("BOT_TOKEN", "")
WEBAPP_URL = os.environ.get("WEBAPP_URL", "")  # masalan: https://username.github.io/blackjack/

RULES = (
    "🃏 Blackjack qoidalari\n\n"
    "• Maqsad: 21 dan oshmasdan dilerdan ko'proq ochko yig'ish\n"
    "• J, Q, K = 10; A = 1 yoki 11\n"
    "• Blackjack 3:2 to'laydi\n"
    "• Diler 17 da to'xtaydi\n\n"
    "O'yin faqat virtual chiplar bilan, haqiqiy pul ishlatilmaydi."
)


def api(method, **params):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/{method}",
        data=json.dumps(params).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)["result"]


def handle(message):
    chat_id = message["chat"]["id"]
    if message["chat"]["type"] != "private":
        return  # web_app tugmasi faqat shaxsiy chatda ishlaydi
    text = message.get("text", "")
    if text.startswith("/help"):
        api("sendMessage", chat_id=chat_id, text=RULES)
        return
    api(
        "sendMessage",
        chat_id=chat_id,
        text="🎰 Blackjack'ga xush kelibsiz!\nSizga 1000 virtual chip beriladi.",
        reply_markup={"inline_keyboard": [[
            {"text": "🃏 O'ynash", "web_app": {"url": WEBAPP_URL}}
        ]]},
    )


def main():
    if not TOKEN or not WEBAPP_URL.startswith("https://"):
        raise SystemExit("BOT_TOKEN va WEBAPP_URL (https://...) ni kiriting")
    api("setChatMenuButton", menu_button={
        "type": "web_app", "text": "O'ynash", "web_app": {"url": WEBAPP_URL}})
    api("setMyCommands", commands=[
        {"command": "start", "description": "O'yinni boshlash"},
        {"command": "help", "description": "Qoidalar"},
    ])
    print("Bot ishga tushdi")
    offset = 0
    while True:
        try:
            for update in api("getUpdates", offset=offset, timeout=30):
                offset = update["update_id"] + 1
                if "message" in update:
                    try:
                        handle(update["message"])
                    except Exception as e:
                        print("Xabar xatosi:", e)
        except Exception as e:
            print("Ulanish xatosi:", e)
            time.sleep(3)


if __name__ == "__main__":
    main()
