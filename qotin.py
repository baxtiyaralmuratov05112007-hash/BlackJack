"""Qora qotin: uchta dama olib tashlanadi, qora g'arg'a damasi qolgan o'yinchi yutqazadi."""
import time

from game108 import RANKS, SUITS, Game, PLAY_GONE, WAIT_GONE, rng

TURN, QUEEN = 30, "Q♠"


def drop_pairs(hand):
    """Raqami yoki harfi bir xil juftlarni olib tashlaydi. Qolgan va tashlanganlarni qaytaradi."""
    single, dropped = {}, []
    for card in hand:
        rank = card[:-1]
        if rank in single:
            dropped += [single.pop(rank), card]
        else:
            single[rank] = card
    return [c for c in hand if c not in dropped], dropped


class Qotin(Game):
    turn_time = TURN

    def __init__(self, code):
        super().__init__(code)
        self.loser = None
        self.last = []  # oxirgi tashlangan juft

    def holding(self):
        return [p for p in self.players if p.hand]

    def start(self):
        if self.phase not in ("wait", "over") or len(self.players) < 2:
            return
        deck = [r + s for r in RANKS for s in SUITS if r != "Q" or s == "♠"]
        rng.shuffle(deck)
        first = rng.randrange(len(self.players))
        for p in self.players:
            p.hand = []
        for i, card in enumerate(deck):
            self.players[(first + i) % len(self.players)].hand.append(card)
        for p in self.players:
            p.hand = drop_pairs(p.hand)[0]
        self.phase, self.loser, self.last = "play", None, []
        self.log = "Juftlar tashlandi"
        self.set_turn(first)

    def set_turn(self, i):
        """i dan boshlab qo'lida kartasi bor o'yinchiga navbat beradi."""
        if self.check_end():
            return
        while not self.players[i % len(self.players)].hand:
            i += 1
        self.turn = i % len(self.players)
        self.deadline = time.time() + TURN

    def check_end(self):
        left = self.holding()
        if len(left) > 1:
            return False
        self.phase, self.deadline = "over", 0
        self.loser = left[0] if left else None
        return True

    def target(self):
        """Navbatdagi o'yinchi kimdan oladi: o'zidan oldingi kartasi bor qo'shnidan."""
        i = self.turn
        while True:
            i = (i - 1) % len(self.players)
            if self.players[i].hand:
                return self.players[i]

    def take_card(self, index):
        p, other = self.players[self.turn], self.target()
        if not 0 <= index < len(other.hand):
            return
        card = other.hand.pop(index)
        p.hand, dropped = drop_pairs(p.hand + [card])
        rng.shuffle(p.hand)  # keyingi o'yinchi karta o'rnini kuzata olmasin
        self.last = dropped
        self.log = f"{p.name} {other.name}dan karta oldi" + (" va juft tashladi" if dropped else "")
        self.set_turn(self.turn + 1)

    def act(self, p, action, card=None, suit=None, index=None):
        if action in ("start", "bot", "unbot"):
            self.lobby_action(p, action)
        elif action == "take" and self.phase == "play" and self.players[self.turn] is p \
                and index is not None:
            self.take_card(index)

    def leave(self, p):
        i = self.players.index(p)
        self.players.pop(i)
        if self.loser is p:
            self.loser = None
        if self.phase != "play":
            return
        self.log = p.name + " chiqib ketdi"
        if not self.players:
            return
        # chiqqan o'yinchining kartalari keyingisiga o'tadi
        heir = self.players[i % len(self.players)]
        heir.hand = drop_pairs(heir.hand + p.hand)[0]
        if len(self.players) < 2:
            self.phase, self.deadline = "over", 0
            return
        if i < self.turn:
            self.turn -= 1
        self.set_turn(self.turn)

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
            self.take_card(rng.randrange(len(self.target().hand)))

    def bot_move(self):
        self.take_card(rng.randrange(len(self.target().hand)))

    def view(self, me):
        play = self.phase == "play"
        mine = play and self.players[self.turn] is me
        other = self.target() if play else None
        return {
            "room": self.code, "phase": self.phase, "log": self.log, "last": self.last,
            "left": max(0, round(self.deadline - time.time())) if play else 0,
            "host": self.host() is me, "bots": sum(p.bot for p in self.players), "turn": mine,
            "loser": self.players.index(self.loser) if self.loser else None,
            "players": [{
                "name": p.name, "avatar": p.avatar, "me": p is me, "count": len(p.hand),
                "turn": play and self.players[self.turn] is p, "target": p is other,
            } for p in self.players],
            "hand": me.hand,  # boshqalarning kartalari hech qachon yuborilmaydi
        }
