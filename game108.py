"""108 karta o'yini (36 karta, 2-5 o'yinchi)."""
import random
import time

SUITS = "♠♥♦♣"
RANKS = ["6", "7", "8", "9", "10", "J", "Q", "K", "A"]
POINTS = {"6": 6, "7": 7, "8": 8, "9": 0, "10": 10, "J": 2, "Q": 3, "K": 4, "A": 11}
LIMIT, SEATS, TURN_TIME, SHOW_TIME, WAIT_GONE, PLAY_GONE = 108, 5, 40, 9, 15, 60
BOT_DELAY = 1.8
BOT_NAMES = ["Aziz", "Malika", "Sardor", "Nilufar", "Jasur", "Dilnoza"]
rng = random.SystemRandom()


class Player:
    def __init__(self, uid, name, avatar):
        self.id, self.name, self.avatar = uid, name, avatar
        self.seen = time.time()
        self.hand, self.score, self.gained, self.out = [], 0, 0, False
        self.bot = False


class Game:
    turn_time = TURN_TIME

    def __init__(self, code):
        self.code = code
        self.players = []  # soat mili tartibida
        self.phase = "wait"  # wait | play | round | over
        self.deck, self.pile = [], []
        self.turn = self.starter = 0
        self.suit = None      # Dama buyurtma qilgan belgi
        self.cover = False    # 8 ni yopish kerak
        self.sixes = 0        # ustma-ust tashlangan 6 lar
        self.drew = False
        self.deadline = 0
        self.log = ""

    # ---------- o'yinchilar ----------
    def find(self, uid):
        return next((p for p in self.players if p.id == uid), None)

    def join(self, uid, name, avatar):
        p = self.find(uid)
        if not p:
            if self.phase not in ("wait", "over"):
                raise ValueError("Bu stolda o'yin boshlangan")
            if len(self.players) >= SEATS:
                bot = next((x for x in self.players if x.bot), None)
                if not bot:
                    raise ValueError("Bu stol to'lgan")
                self.players.remove(bot)  # odam kelsa bot joy beradi
            p = Player(uid, name, avatar)
            self.players.append(p)
        p.seen = time.time()
        return p

    def host(self):
        return next((p for p in self.players if not p.bot), None)

    def add_bot(self):
        if self.phase not in ("wait", "over") or len(self.players) >= SEATS:
            return
        used = {p.name for p in self.players}
        name = rng.choice([n for n in BOT_NAMES if "🤖 " + n not in used])
        bot = Player("ai-" + name, "🤖 " + name, rng.randrange(6))
        bot.bot = True
        self.players.append(bot)

    def lobby_action(self, p, action):
        """Boshlash va bot qo'shish/olish faqat stol egasiga."""
        if p is not self.host():
            return
        if action == "start":
            self.start()
        elif action == "bot":
            self.add_bot()
        elif action == "unbot" and self.phase in ("wait", "over"):
            bot = next((x for x in reversed(self.players) if x.bot), None)
            if bot:
                self.players.remove(bot)

    def run_bots(self):
        """Botlarni stolda ushlaydi va navbati kelsa biroz kutib yuradi."""
        if not self.host():
            self.players.clear()
            return
        now = time.time()
        for p in self.players:
            if p.bot:
                p.seen = now
        if self.phase == "play" and self.players[self.turn].bot \
                and self.deadline - now <= self.turn_time - BOT_DELAY:
            self.bot_move()

    def bot_move(self):
        p = self.players[self.turn]
        cards = [c for c in p.hand if self.playable(p, c)]
        if cards:
            # avval katta ochkoli kartadan qutuladi, Damani oxiriga saqlaydi
            card = max(cards, key=lambda c: (c[:-1] != "Q", POINTS[c[:-1]]))
            suit = max(SUITS, key=lambda x: sum(c[-1] == x and c != card for c in p.hand))
            return self.play(p, card, suit)
        before = (len(p.hand), self.turn, self.drew)
        self.draw(p)
        if before == (len(p.hand), self.turn, self.drew):
            self.auto()

    def alive(self):
        return [p for p in self.players if not p.out]

    def leave(self, p):
        if self.phase in ("wait", "over"):
            self.players.remove(p)
            return
        i = self.players.index(p)
        current = i == self.turn
        self.pile[:0] = p.hand          # kartalari o'yinga qaytadi
        self.players.pop(i)
        if i < self.turn:
            self.turn -= 1
        if i < self.starter:
            self.starter -= 1
        self.log = p.name + " chiqib ketdi"
        if len(self.alive()) < 2:
            self.phase, self.deadline = "over", 0
        elif current and self.phase == "play":
            self.cover, self.drew, self.sixes = False, False, 0
            self.turn = (self.turn - 1) % len(self.players)
            self.next_turn()

    # ---------- raund ----------
    def start(self):
        if self.phase not in ("wait", "over") or len(self.players) < 2:
            return
        for p in self.players:
            p.score, p.gained, p.out = 0, 0, False
        self.starter = rng.randrange(len(self.players))
        self.deal()

    def deal(self):
        self.deck = [r + s for r in RANKS for s in SUITS]
        rng.shuffle(self.deck)
        self.pile, self.suit, self.cover, self.sixes, self.drew = [], None, False, 0, False
        for p in self.players:
            p.hand, p.gained = [], 0
        for p in self.alive():
            p.hand = [self.deck.pop() for _ in range(3)]
        first = self.players[self.starter]
        first.hand.append(self.deck.pop())  # boshlovchida 4 ta
        self.turn, self.phase = self.starter, "play"
        self.deadline = time.time() + TURN_TIME
        self.log = first.name + " boshlaydi"

    def step(self, i):
        """i dan keyingi o'yindagi o'yinchi."""
        while True:
            i = (i + 1) % len(self.players)
            if not self.players[i].out:
                return i

    def next_turn(self):
        self.turn, self.drew = self.step(self.turn), False
        p = self.players[self.turn]
        if self.sixes and not any(c[:-1] == "6" for c in p.hand):
            self.give(p, self.sixes)
            self.log = f"{p.name} {self.sixes} ta karta oldi"
            self.sixes = 0
            self.turn = self.step(self.turn)
        self.deadline = time.time() + TURN_TIME

    def take(self):
        if not self.deck and len(self.pile) > 1:
            self.deck, self.pile = self.pile[:-1], self.pile[-1:]
            rng.shuffle(self.deck)
        return self.deck.pop() if self.deck else None

    def give(self, p, n):
        for _ in range(n):
            c = self.take()
            if c:
                p.hand.append(c)

    def playable(self, p, card):
        if card not in p.hand:
            return False
        if not self.pile:
            return True
        rank, suit, top = card[:-1], card[-1], self.pile[-1]
        if self.sixes:
            return rank == "6"
        if rank == "Q":
            return True
        if self.suit:
            return suit == self.suit
        return rank == top[:-1] or suit == top[-1]

    def play(self, p, card, suit=None):
        rank = card[:-1]
        if rank == "Q" and len(p.hand) > 1 and suit not in SUITS:
            return
        p.hand.remove(card)
        self.pile.append(card)
        self.suit, self.cover, self.drew = None, False, False
        self.log = f"{p.name}: {card}"
        self.deadline = time.time() + TURN_TIME
        if rank == "8":
            self.cover = True  # o'zi yopadi, navbat o'tmaydi
            if not p.hand and not self.deck and len(self.pile) < 2:
                self.cover = False
                self.end_round(p)
            return
        if rank == "Q" and p.hand:
            self.suit = suit

        penalty = {"7": 2}.get(rank, 4 if card == "K♠" else 0)
        skip = rank == "A" or penalty
        if rank == "6":
            self.sixes += 1
        if skip:
            victim = self.players[self.step(self.turn)]
            self.give(victim, penalty)
            self.log += f" → {victim.name} " + (f"+{penalty}" if penalty else "o'tkazadi")
        if not p.hand:
            if self.sixes:
                self.give(self.players[self.step(self.turn)], self.sixes)
            self.end_round(p)
            return
        if skip:
            self.turn = self.step(self.turn)
        self.next_turn()

    def draw(self, p):
        if self.cover:
            # mos karta chiqquncha olinadi
            while True:
                c = self.take()
                if not c:
                    if not any(self.playable(p, x) for x in p.hand):
                        self.cover = False  # koloda tugadi
                        self.next_turn()
                    return
                p.hand.append(c)
                self.drew = True
                if self.playable(p, c):
                    return
        elif self.sixes:
            self.give(p, self.sixes)
            self.sixes = 0
            self.next_turn()
        elif not self.drew and self.pile:
            self.give(p, 1)
            self.drew = True

    def end_round(self, winner):
        self.sixes, self.cover, self.suit = 0, False, None
        for p in self.alive():
            p.gained = sum(POINTS[c[:-1]] for c in p.hand)
            p.score += p.gained
        for p in self.players:
            p.out = p.out or p.score >= LIMIT
        self.log = winner.name + " raundni yutdi"
        self.phase = "over" if len(self.alive()) < 2 else "round"
        self.deadline = time.time() + SHOW_TIME

    # ---------- so'rovlar ----------
    def act(self, p, action, card=None, suit=None):
        if action in ("start", "bot", "unbot"):
            return self.lobby_action(p, action)
        if self.phase != "play" or self.players[self.turn] is not p:
            return
        if action == "play" and self.playable(p, card):
            self.play(p, card, suit)
        elif action == "draw":
            self.draw(p)
        elif action == "pass" and self.drew and not self.cover:
            self.next_turn()

    def auto(self):
        """Vaqt tugaganda o'yinchi o'rniga yuradi."""
        p = self.players[self.turn]
        for _ in range(2):
            card = next((c for c in p.hand if self.playable(p, c)), None)
            if card:
                return self.play(p, card, rng.choice(SUITS))
            turn = self.turn
            self.draw(p)
            if self.phase != "play" or self.turn != turn:
                return
        if self.cover:
            self.cover = False
        self.next_turn()

    def tick(self):
        now = time.time()
        limit = WAIT_GONE if self.phase in ("wait", "over") else PLAY_GONE
        for p in list(self.players):
            if now - p.seen > limit and p in self.players:
                self.leave(p)
        self.run_bots()
        if not self.players:
            return
        if self.phase == "play" and now >= self.deadline:
            self.auto()
        elif self.phase == "round" and now >= self.deadline:
            self.starter = self.step(self.starter)
            self.deal()

    def view(self, me):
        mine = self.phase == "play" and self.players[self.turn] is me
        return {
            "room": self.code, "phase": self.phase,
            "left": max(0, round(self.deadline - time.time())) if self.phase == "play" else 0,
            "top": self.pile[-1] if self.pile else None,
            "deck": len(self.deck), "suit": self.suit, "log": self.log,
            "host": self.host() is me, "bots": sum(p.bot for p in self.players),
            "players": [{
                "name": p.name, "avatar": p.avatar, "me": p is me, "count": len(p.hand),
                "score": p.score, "gained": p.gained, "out": p.out,
                "turn": self.phase == "play" and self.players[self.turn] is p,
                "cards": p.hand if self.phase in ("round", "over") else [],
            } for p in self.players],
            "hand": me.hand,
            "playable": [c for c in me.hand if mine and self.playable(me, c)],
            "turn": mine,
            "draw": mine and (self.cover or self.sixes > 0 or (not self.drew and bool(self.pile))),
            "pass": mine and self.drew and not self.cover,
            "cover": mine and self.cover,
        }
