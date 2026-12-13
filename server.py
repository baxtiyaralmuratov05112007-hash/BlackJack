"""Ko'p o'yinchili Blackjack: Mini App serveri + Telegram bot. Faqat virtual chiplar.
Qo'shimcha kutubxona kerak emas (Python 3.8+)."""
import hashlib
import hmac
import json
import os
import secrets
import signal
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl

from backup import Backup
from game108 import Game
from qotin import Qotin

TOKEN = os.environ.get("BOT_TOKEN", "")
URL = (os.environ.get("WEBAPP_URL") or os.environ.get("RENDER_EXTERNAL_URL", "")).rstrip("/")
PORT = int(os.environ.get("PORT", "8000"))
DEV = os.environ.get("DEV") == "1"  # faqat kompyuterda sinash uchun
HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "balances.json")

SEATS, START, BET_TIME, TURN_TIME, SHOW_TIME, IDLE = 5, 1000, 15, 20, 7, 15
rng = secrets.SystemRandom()
lock = threading.RLock()
rooms = {}
games = {}   # 108 va Qora qotin stollari
CARD_GAMES = {"/api/108": Game, "/api/qotin": Qotin}
online = {}  # uid -> oxirgi so'rov vaqti
invited = {}  # (kimdan, kimga) -> vaqt
dirty, store = False, None
INVITE_WAIT, MAX_FRIENDS = 30, 100
TITLES = {"bj": "Blackjack", "108": "108", "qotin": "Qora qotin"}
BOT_NAME = ""
DAILY, REF_BONUS, AVATARS, DAY = 500, 50, 6, 86400

try:
    with open(DB, encoding="utf-8") as f:
        users = json.load(f)
except (OSError, ValueError):
    users = {}


def user(uid, name):
    u = users.setdefault(uid, {"balance": START})
    for key, val in (("avatar", 0), ("games", 0), ("wins", 0), ("daily", 0), ("nick", "")):
        u.setdefault(key, val)
    u.setdefault("friends", [])
    u["name"] = u["nick"] or name
    return u


def befriend(a, b):
    """Ikkala o'yinchini bir-birining do'stlar ro'yxatiga qo'shadi."""
    with lock:
        if a == b or a not in users or b not in users:
            return
        changed = False
        for x, y in ((a, b), (b, a)):
            friends = users[x].setdefault("friends", [])
            if y not in friends and len(friends) < MAX_FRIENDS:
                friends.append(y)
                changed = True
        if changed:
            save()


def friend_list(uid):
    now = time.time()
    rows = [{"id": f, "name": users[f]["name"], "avatar": users[f].get("avatar", 0),
             "online": now - online.get(f, 0) < 30}
            for f in users[uid]["friends"] if f in users]
    return {"friends": sorted(rows, key=lambda r: (not r["online"], r["name"].lower()))}


def invite(uid, friend, kind, code):
    """Do'stga bot orqali taklif xabarini yuboradi."""
    with lock:
        if friend not in users[uid]["friends"] or kind not in TITLES or not code:
            return 400, {"error": "Taklif yuborib bo'lmadi"}
        if not BOT_NAME:
            return 409, {"error": "Bot hozir ulanmagan"}
        if time.time() - invited.get((uid, friend), 0) < INVITE_WAIT:
            return 409, {"error": "Biroz kutib, qayta yuboring"}
        invited[(uid, friend)] = time.time()
        name = users[uid]["name"]
    query = f"?room={code}" if kind == "bj" else f"?g={kind}&room={code}"
    try:  # tarmoq so'rovi qulfdan tashqarida
        tg("sendMessage", chat_id=int(friend),
           text=f"🎮 {name} sizni {TITLES[kind]} o'ynashga chaqiryapti!",
           reply_markup={"inline_keyboard": [[
               {"text": "✅ Qo'shilish", "web_app": {"url": URL + "/" + query}}]]})
    except Exception as e:
        print("Taklif xatosi:", type(e).__name__)
        return 409, {"error": "Yetkazilmadi: do'stingiz botga /start yuborsin"}
    return 200, {"ok": True}


def referral(new_id, name, ref_id):
    """Do'st havolasi orqali birinchi marta kirgan o'yinchi uchun mukofot."""
    with lock:
        if new_id in users or ref_id not in users or new_id == ref_id:
            return False
        user(new_id, name)
        users[ref_id]["balance"] += REF_BONUS
        save()
        return True


def save():
    global dirty
    dirty = True
    with open(DB + ".tmp", "w", encoding="utf-8") as f:
        json.dump(users, f)
    os.replace(DB + ".tmp", DB)


# ---------- kartalar ----------
def new_shoe():
    cards = [r + s for r in ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
             for s in "♠♥♦♣"] * 6
    rng.shuffle(cards)
    return cards


def value(card):
    r = card[:-1]
    return 11 if r == "A" else 10 if r in ("J", "Q", "K") else int(r)


def score(cards):
    total = sum(map(value, cards))
    aces = sum(c[:-1] == "A" for c in cards)
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total


def natural(cards):
    return len(cards) == 2 and score(cards) == 21


class Player:
    def __init__(self, uid, name):
        self.id, self.name = uid, name
        self.seen = time.time()
        self.bet = 0
        self.hands = []  # [{"cards": [], "bet": n, "done": bool, "result": ""}]
        self.net = None

    @property
    def balance(self):
        return users[self.id]["balance"]

    @balance.setter
    def balance(self, v):
        users[self.id]["balance"] = v


class Room:
    def __init__(self, code, private):
        self.code, self.private = code, private
        self.players = []
        self.shoe = new_shoe()
        self.dealer = []
        self.phase = "bet"
        self.turn = None  # (player, hand_index)
        self.deadline = 0

    def draw(self):
        return self.shoe.pop()

    def start(self):
        if len(self.shoe) < 80:
            self.shoe = new_shoe()
        active = [p for p in self.players if p.bet]
        for p in active:
            p.hands = [{"cards": [], "bet": p.bet, "done": False, "result": ""}]
        self.dealer = []
        for _ in range(2):
            for p in active:
                p.hands[0]["cards"].append(self.draw())
            self.dealer.append(self.draw())
        self.phase = "play"
        if value(self.dealer[0]) >= 10 and natural(self.dealer):
            self.finish()
        else:
            self.advance()

    def advance(self):
        """Navbatni yakunlanmagan birinchi qo'lga o'tkazadi."""
        for p in self.players:
            for i, h in enumerate(p.hands):
                if score(h["cards"]) >= 21:
                    h["done"] = True
                if not h["done"]:
                    if not self.turn or self.turn != (p, i):
                        self.deadline = time.time() + TURN_TIME
                    self.turn = (p, i)
                    return
        if any(score(h["cards"]) <= 21 for p in self.players for h in p.hands):
            while score(self.dealer) < 17:
                self.dealer.append(self.draw())
        self.finish()

    def finish(self):
        self.phase, self.turn = "result", None
        self.deadline = time.time() + SHOW_TIME
        d, dbj = score(self.dealer), natural(self.dealer)
        for p in self.players:
            if not p.hands:
                continue
            paid = staked = 0
            for h in p.hands:
                s = score(h["cards"])
                pbj = len(p.hands) == 1 and natural(h["cards"])
                pay, res = 0, "lose"
                if s > 21:
                    res = "bust"
                elif pbj and not dbj:
                    pay, res = h["bet"] + h["bet"] * 3 // 2, "blackjack"
                elif dbj and not pbj:
                    pass
                elif d > 21 or s > d:
                    pay, res = h["bet"] * 2, "win"
                elif s == d:
                    pay, res = h["bet"], "push"
                h["result"], h["done"] = res, True
                paid += pay
                staked += h["bet"]
            p.balance += paid
            p.net = paid - staked
            users[p.id]["games"] += 1
            users[p.id]["wins"] += p.net > 0
        save()

    def reset(self):
        self.phase, self.dealer, self.deadline, self.turn = "bet", [], 0, None
        for p in self.players:
            p.bet, p.hands, p.net = 0, [], None

    def act(self, p, action, amount):
        if self.phase == "bet":
            if action == "bet" and amount in (10, 50, 100, 500) and amount <= p.balance:
                p.balance -= amount
                p.bet += amount
                self.deadline = self.deadline or time.time() + BET_TIME
                save()
            elif action == "clear" and p.bet:
                p.balance += p.bet
                p.bet = 0
                if not any(x.bet for x in self.players):
                    self.deadline = 0
                save()
            elif action == "ready" and p.bet:
                self.deadline = time.time()
            elif action == "bonus" and p.balance < 10 and not p.bet:
                p.balance += START
                save()
            return
        if self.phase != "play" or not self.turn or self.turn[0] is not p:
            return
        i = self.turn[1]
        h = p.hands[i]
        cards = h["cards"]
        if action == "hit":
            cards.append(self.draw())
            self.deadline = time.time() + TURN_TIME
        elif action == "stand":
            h["done"] = True
        elif action == "double" and len(cards) == 2 and p.balance >= h["bet"]:
            p.balance -= h["bet"]
            h["bet"] *= 2
            cards.append(self.draw())
            h["done"] = True
            save()
        elif action == "split" and self.can_split(p):
            p.balance -= h["bet"]
            other = {"cards": [cards.pop()], "bet": h["bet"], "done": False, "result": ""}
            p.hands.append(other)
            aces = cards[0][:-1] == "A"
            for x in (h, other):
                x["cards"].append(self.draw())
                x["done"] = aces
            self.deadline = time.time() + TURN_TIME
            save()
        else:
            return
        self.advance()

    def can_split(self, p):
        if len(p.hands) != 1:
            return False
        h = p.hands[0]
        c = h["cards"]
        return len(c) == 2 and value(c[0]) == value(c[1]) and p.balance >= h["bet"]

    def remove(self, p):
        if self.phase == "bet":
            p.balance += p.bet
            p.bet = 0
            save()
        self.players.remove(p)

    def tick(self):
        now = time.time()
        for p in list(self.players):
            gone = now - p.seen > IDLE
            if gone and (self.phase != "play" or not p.hands):
                self.remove(p)
        if self.phase == "bet":
            betting = [p for p in self.players if p.bet]
            if betting and (now >= self.deadline or len(betting) == len(self.players)
                            and len(betting) > 1):
                self.start()
            elif not betting:
                self.deadline = 0
        elif self.phase == "play":
            p, i = self.turn
            if now >= self.deadline or now - p.seen > IDLE:
                p.hands[i]["done"] = True
                self.advance()
        elif now >= self.deadline:
            self.reset()

    def view(self, me):
        hidden = self.phase == "play"
        dealer = [self.dealer[0], "??"] if hidden else self.dealer
        turn = self.turn
        mine = bool(turn and turn[0] is me)
        h = me.hands[turn[1]] if mine else None
        return {
            "room": self.code,
            "private": self.private,
            "phase": self.phase,
            "left": max(0, round(self.deadline - time.time())) if self.deadline else 0,
            "dealer": dealer,
            "dealerScore": score([c for c in dealer if c != "??"]) if dealer else 0,
            "players": [{
                "name": p.name, "avatar": users[p.id]["avatar"], "me": p is me, "bet": p.bet, "balance": p.balance, "net": p.net,
                "hands": [{"cards": x["cards"], "bet": x["bet"], "score": score(x["cards"]),
                           "result": x["result"],
                           "active": bool(turn and turn[0] is p and turn[1] == i)}
                          for i, x in enumerate(p.hands)],
            } for p in self.players],
            "me": {"balance": me.balance, "bet": me.bet, "turn": mine,
                   "double": mine and len(h["cards"]) == 2 and me.balance >= h["bet"],
                   "split": mine and self.can_split(me)},
            "bot": BOT_NAME,
        }


def find(uid):
    for room in rooms.values():
        for p in room.players:
            if p.id == uid:
                return room, p
    return None, None


def join(uid, name, code):
    """O'yinchini stolga o'tqazadi. code: "" - istalgan ochiq stol."""
    room, player = find(uid)
    if room and (not code or room.code == code):
        return room, player
    target = rooms.get(code) if code else next(
        (r for r in rooms.values() if not r.private and len(r.players) < SEATS), None)
    if target and len(target.players) >= SEATS:
        raise ValueError("Bu stol to'lgan")
    if room:
        if room.phase == "play" and player.hands:
            raise ValueError("Avval joriy o'yinni tugating")
        room.remove(player)
    if not target:
        new_code = code or secrets.token_hex(3)
        target = rooms[new_code] = Room(new_code, bool(code))
    player = Player(uid, user(uid, name)["name"])
    target.players.append(player)
    return target, player


def auth(init_data, dev_id):
    """Telegram initData imzosini tekshiradi."""
    if TOKEN and init_data:
        data = dict(parse_qsl(init_data))
        given = data.pop("hash", "")
        check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
        key = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
        good = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(good, given) and time.time() - int(data.get("auth_date", 0)) < 86400:
            u = json.loads(data["user"])
            return str(u["id"]), (u.get("first_name") or "O'yinchi")[:20]
    if DEV and dev_id:
        return "dev" + str(dev_id)[:20], "Mehmon " + str(dev_id)[:4]
    return None


def profile(uid):
    u, now = users[uid], time.time()
    top = max(users.values(), key=lambda x: x["balance"])
    return {
        "id": uid, "name": u["name"], "balance": u["balance"], "avatar": u["avatar"],
        "games": u["games"], "wins": u["wins"],
        "level": 1 + u["games"] // 10, "xp": u["games"] % 10 * 10,
        "dailyIn": max(0, int(u["daily"] + DAY - now)),
        "online": sum(now - t < 30 for t in online.values()),
        "top": top["name"], "bot": BOT_NAME,
    }


def join_cards(cls, uid, name, avatar, code):
    game = next((g for g in games.values() if g.find(uid)), None)
    if game and type(game) is cls and (not code or game.code == code):
        return game, game.join(uid, name, avatar)
    if code:
        target = games.get(code)
        if target and type(target) is not cls:
            raise ValueError("Bu kod boshqa o'yinniki")
    else:
        target = next((g for g in games.values() if g.public and type(g) is cls
                       and g.phase in ("wait", "over") and len(g.players) < 5), None)
    if not target:
        new = code or secrets.token_hex(3)
        target = games[new] = cls(new)
        target.public = not code
    player = target.join(uid, name, avatar)  # to'lgan bo'lsa xato beradi
    if game:
        game.leave(game.find(uid))
    return target, player


def api(path, body):
    who = auth(body.get("initData", ""), body.get("dev"))
    if not who:
        return 401, {"error": "O'yinni Telegram bot ichidan oching"}
    uid, name = who
    code = "".join(c for c in str(body.get("room", "")) if c.isalnum())[:12]
    if path == "/api/invite":
        with lock:
            user(uid, name)
        return invite(uid, str(body.get("friend", "")), body.get("kind"), code)
    with lock:
        online[uid] = time.time()
        u = user(uid, name)
        if path == "/api/friends":
            return 200, friend_list(uid)
        if path == "/api/unfriend":
            other = str(body.get("friend", ""))
            for a, b in ((uid, other), (other, uid)):
                if a in users and b in users[a].get("friends", []):
                    users[a]["friends"].remove(b)
                    save()
            return 200, friend_list(uid)
        if path == "/api/me":
            return 200, profile(uid)
        if path == "/api/top":
            top = sorted(users.values(), key=lambda x: -x["balance"])[:10]
            return 200, {"top": [[x["name"], x["balance"], x.get("avatar", 0)] for x in top]}
        if path == "/api/profile":
            avatar = body.get("avatar")
            if isinstance(avatar, int) and 0 <= avatar < AVATARS:
                u["avatar"] = avatar
            if "nick" in body:
                u["nick"] = " ".join(str(body["nick"]).split())[:16]
                u["name"] = u["nick"] or name
                room, player = find(uid)
                if player:
                    player.name = u["name"]
            save()
            return 200, profile(uid)
        if path == "/api/daily":
            if time.time() - u["daily"] < DAY:
                return 409, {"error": "Bugungi mukofot olingan"}
            u["daily"] = time.time()
            u["balance"] += DAILY
            save()
            return 200, profile(uid)
        if path == "/api/leave":
            for g in games.values():
                if g.find(uid):
                    g.leave(g.find(uid))
            room, player = find(uid)
            if player:
                if room.phase == "play" and player.hands:
                    return 409, {"error": "Avval joriy o'yinni tugating"}
                room.remove(player)
            return 200, profile(uid)
        if path in CARD_GAMES:
            try:
                game, player = join_cards(CARD_GAMES[path], uid, u["name"], u["avatar"], code)
            except ValueError as e:
                return 409, {"error": str(e)}
            if not game.public:  # yopiq xonadagilar do'st bo'ladi
                for other in game.players:
                    befriend(uid, other.id)
            if body.get("action"):
                card, suit = body.get("card"), body.get("suit")
                if body["action"] == "take":
                    index = body.get("index")
                    if isinstance(game, Qotin) and isinstance(index, int):
                        game.act(player, "take", index=index)
                else:
                    game.act(player, body["action"], card if isinstance(card, str) else None,
                             suit if isinstance(suit, str) and len(suit) == 1 else None)
            game.tick()
            return 200, {**game.view(player), "bot": BOT_NAME}
        try:
            room, player = join(uid, name, code)
        except ValueError as e:
            return 409, {"error": str(e)}
        player.seen = time.time()
        if room.private:
            for other in room.players:
                befriend(uid, other.id)
        if path == "/api/act":
            amount = body.get("amount")
            room.act(player, body.get("action"), amount if isinstance(amount, int) else 0)
        room.tick()
        return 200, room.view(player)


IMAGES = {"/img/hero.jpg"} | {f"/img/a{i}.jpg" for i in range(AVATARS)}
APIS = {"/api/" + x for x in ("me", "state", "act", "top", "profile", "daily", "leave", "108", "qotin",
                               "friends", "unfriend", "invite")}


class Handler(BaseHTTPRequestHandler):
    timeout = 20

    def reply(self, status, data, kind="application/json", cache="no-store"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in IMAGES:
            with open(os.path.join(HERE, path[1:]), "rb") as f:
                self.reply(200, f.read(), "image/jpeg", "max-age=86400")
        elif path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                self.reply(200, f.read(), "text/html; charset=utf-8")
        else:
            self.reply(404, b"404", "text/plain")

    do_HEAD = do_GET

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", 0))
            if self.path not in APIS or not 0 < size < 8192:
                raise ValueError
            body = json.loads(self.rfile.read(size))
            status, result = api(self.path, body)
        except (ValueError, KeyError, TypeError, AttributeError):
            status, result = 400, {"error": "Noto'g'ri so'rov"}
        self.reply(status, json.dumps(result).encode())

    def log_message(self, *args):
        pass


def ticker():
    while True:
        time.sleep(0.5)
        with lock:
            for code, room in list(rooms.items()):
                try:
                    room.tick()
                except Exception as e:
                    print("Stol xatosi:", e)
                if not room.players:
                    del rooms[code]
            for code, game in list(games.items()):
                try:
                    game.tick()
                except Exception as e:
                    print("Karta o'yini xatosi:", e)
                if not game.players:
                    del games[code]


# ---------- doimiy saqlash ----------
def flush():
    global dirty
    if not store or not dirty:
        return
    with lock:
        text, dirty = json.dumps(users), False
    if not store.write(text):
        dirty = True


def backup_loop():
    while True:
        time.sleep(20)
        flush()


def shutdown(*_):
    flush()
    os._exit(0)


# ---------- Telegram bot ----------
def tg(method, **params):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/{method}",
        data=json.dumps(params).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)["result"]


def handle(message):
    if message["chat"]["type"] != "private":
        return
    words = message.get("text", "").split()
    url, text = URL + "/", "🎰 Blackjack'ga xush kelibsiz!\nO'yin faqat virtual chiplar bilan."
    if words[:1] == ["/id"]:
        tg("sendMessage", chat_id=message["chat"]["id"], text=f"Sizning ID: {message['chat']['id']}")
        return
    sender = message.get("from", {})
    sid, sname = str(sender.get("id")), (sender.get("first_name") or "O'yinchi")[:20]
    parts = words[1].split("_") if len(words) > 1 else []
    if parts[:1] == ["ref"] and len(parts) == 2:
        ref = parts[1]
        if referral(sid, sname, ref):
            try:
                tg("sendMessage", chat_id=int(ref), text=f"🎁 Do'stingiz qo'shildi: +{REF_BONUS} tanga!")
            except Exception as e:
                print("Referal xabari:", type(e).__name__)
    # havolada taklif qilgan odamning ID si bor: ikkalasi do'st bo'ladi
    inviter = parts[-1] if (parts[:1] == ["ref"] and len(parts) == 2) or (
        parts[:1] in (["room"], ["k108"], ["qq"]) and len(parts) == 3) else None
    if inviter and inviter in users:
        with lock:
            user(sid, sname)
        befriend(sid, inviter)
    if parts[:1] == ["k108"] and len(parts) > 1:
        code = "".join(c for c in parts[1] if c.isalnum())[:12]
        url += "?g=108&room=" + code
        text = "🃏 Sizni 108 o'yiniga taklif qilishdi!"
    if parts[:1] == ["qq"] and len(parts) > 1:
        code = "".join(c for c in parts[1] if c.isalnum())[:12]
        url += "?g=qotin&room=" + code
        text = "♠ Sizni Qora qotin o'yiniga taklif qilishdi!"
    if parts[:1] == ["room"] and len(parts) > 1:
        code = "".join(c for c in parts[1] if c.isalnum())[:12]
        url += "?room=" + code
        text = "👥 Sizni stolga taklif qilishdi!"
    tg("sendMessage", chat_id=message["chat"]["id"], text=text,
       reply_markup={"inline_keyboard": [[{"text": "🃏 O'ynash", "web_app": {"url": url}}]]})


def bot():
    global BOT_NAME
    offset = 0
    while True:
        try:
            if not BOT_NAME:
                name = tg("getMe")["username"]
                tg("setChatMenuButton", menu_button={
                    "type": "web_app", "text": "O'ynash", "web_app": {"url": URL + "/"}})
                BOT_NAME = name
                print("Bot ishga tushdi: @" + name)
            for update in tg("getUpdates", offset=offset, timeout=30):
                offset = update["update_id"] + 1
                if "message" in update:
                    try:
                        handle(update["message"])
                    except Exception as e:
                        print("Xabar xatosi:", e)
        except Exception as e:
            print("Telegram xatosi:", e)
            time.sleep(5)


def main():
    global store
    chat = os.environ.get("BACKUP_CHAT", "")
    if TOKEN and chat:
        store = Backup(TOKEN, chat, tg)
        users.update(store.restore())
        print("Doimiy saqlash:", "yoqildi" if store.ready else "ISHLAMADI", len(users), "o'yinchi")
        threading.Thread(target=backup_loop, daemon=True).start()
        signal.signal(signal.SIGTERM, shutdown)
    threading.Thread(target=ticker, daemon=True).start()
    if TOKEN and URL.startswith("https://"):
        threading.Thread(target=bot, daemon=True).start()
    else:
        print("BOT_TOKEN yoki https manzil yo'q: bot ishga tushmadi")
    print("Server:", PORT)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
