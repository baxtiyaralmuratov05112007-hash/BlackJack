"""Ma'lumotni Telegram chatida saqlaydi: bitta fayl yuboriladi, pin qilinadi va yangilab boriladi.
Render bepul tarifida disk o'chib ketadi, shu sabab kerak."""
import json
import time
import urllib.request
import uuid

FILE = "blackjack-data.json"


class Backup:
    def __init__(self, token, chat_id, tg):
        self.token, self.chat_id, self.tg = token, chat_id, tg
        self.message_id = None
        self.ready = False  # tiklanmaguncha yozilmaydi, aks holda eski nusxa o'chib ketadi

    def restore(self):
        for attempt in range(5):
            try:
                pinned = self.tg("getChat", chat_id=self.chat_id).get("pinned_message") or {}
                doc = pinned.get("document") or {}
                data = {}
                if doc.get("file_name") == FILE:
                    path = self.tg("getFile", file_id=doc["file_id"])["file_path"]
                    data = self.download(path)
                    self.message_id = pinned["message_id"]
                self.ready = True
                return data
            except Exception as e:
                print("Nusxani tiklashda xato:", type(e).__name__)
                time.sleep(2 + attempt)
        return {}

    def download(self, path):
        url = f"https://api.telegram.org/file/bot{self.token}/{path}"
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.load(r)

    def upload(self, method, fields, name, content):
        mark = uuid.uuid4().hex
        body = b""
        for key, value in fields.items():
            body += (f'--{mark}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n'
                     f"{value}\r\n").encode()
        body += (f'--{mark}\r\nContent-Disposition: form-data; name="{name}"; filename="{FILE}"\r\n'
                 "Content-Type: application/json\r\n\r\n").encode() + content + f"\r\n--{mark}--\r\n".encode()
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{self.token}/{method}", data=body,
            headers={"Content-Type": "multipart/form-data; boundary=" + mark})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)["result"]

    def write(self, text):
        """Muvaffaqiyatli saqlansa True."""
        if not self.ready:
            return False
        content = text.encode()
        if self.message_id:
            try:
                media = json.dumps({"type": "document", "media": "attach://file"})
                self.upload("editMessageMedia", {"chat_id": self.chat_id, "message_id": self.message_id,
                                                 "media": media}, "file", content)
                return True
            except Exception as e:
                if "400" not in str(e):
                    print("Saqlashda xato:", type(e).__name__)
                    return False
                self.message_id = None  # xabar o'chirilgan: yangisini yuboramiz
        try:
            sent = self.upload("sendDocument", {"chat_id": self.chat_id, "disable_notification": "true",
                                                "caption": "O'yin ma'lumotlari. O'chirmang."},
                               "document", content)
            self.tg("pinChatMessage", chat_id=self.chat_id, message_id=sent["message_id"],
                    disable_notification=True)
            self.message_id = sent["message_id"]
            return True
        except Exception as e:
            print("Saqlashda xato:", type(e).__name__)
            return False
