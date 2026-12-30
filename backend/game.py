import random
from dataclasses import dataclass, asdict
from typing import Optional

COLORS = ["red", "blue", "green", "yellow"]
ACTIONS = ["skip", "reverse", "draw2"]
WILD_TYPES = ["wild", "wild4"]

def make_deck():
    deck = []
    for color in COLORS:
        deck.append({"color": color, "value": "0"})
        for n in range(1, 10):
            deck.extend([{"color": color, "value": str(n)}] * 2)
        for action in ACTIONS:
            deck.extend([{"color": color, "value": action}] * 2)
    deck.extend([{"color": "wild", "value": "wild"} for _ in range(4)])
    deck.extend([{"color": "wild", "value": "wild4"} for _ in range(4)])
    random.shuffle(deck)
    return deck

def can_play(card, top, active_color):
    return (
        card["color"] == "wild"
        or card["color"] == active_color
        or card["value"] == top["value"]
    )

def safe_card(card):
    return {"color": card["color"], "value": card["value"]}

@dataclass
class Game:
    room_id: str
    players: list
    hands: dict
    deck: list
    discard: list
    turn: int = 0
    direction: int = 1
    active_color: str = "red"
    status: str = "playing"
    winner: Optional[int] = None
    pending_draw: int = 0
    uno_pending: list = None

    @classmethod
    def new(cls, room_id, players):
        deck = make_deck()
        hands = {str(p["id"]): [deck.pop() for _ in range(7)] for p in players}
        first = deck.pop()
        while first["color"] == "wild":
            deck.insert(0, first)
            random.shuffle(deck)
            first = deck.pop()
        return cls(
            room_id=room_id, players=players, hands=hands, deck=deck,
            discard=[first], active_color=first["color"], uno_pending=[]
        )

    @property
    def top(self):
        return self.discard[-1]

    def current_player(self):
        return self.players[self.turn]

    def next_turn(self, steps=1):
        self.turn = (self.turn + self.direction * steps) % len(self.players)

    def draw_one(self, user_id):
        if not self.deck:
            if len(self.discard) > 1:
                top = self.discard[-1]
                self.deck = self.discard[:-1]
                self.discard = [top]
                random.shuffle(self.deck)
        if self.deck:
            self.hands[str(user_id)].append(self.deck.pop())
            return True
        return False

    def public_state(self, viewer_id):
        hand = self.hands.get(str(viewer_id), [])
        return {
            "room_id": self.room_id,
            "players": [
                {"id": p["id"], "name": p["name"],
                 "card_count": len(self.hands[str(p["id"])]),
                 "is_turn": i == self.turn}
                for i, p in enumerate(self.players)
            ],
            "hand": [safe_card(c) for c in hand],
            "top_card": safe_card(self.top),
            "active_color": self.active_color,
            "direction": self.direction,
            "status": self.status,
            "winner": self.winner,
            "current_player_id": self.current_player()["id"],
            "uno_pending": self.uno_pending or [],
            "can_draw": str(viewer_id) == str(self.current_player()["id"]),
        }

    def play(self, user_id, card_index, chosen_color=None):
        if self.status != "playing":
            raise ValueError("O‘yin yakunlangan.")
        player = self.current_player()
        if str(player["id"]) != str(user_id):
            raise ValueError("Hozir sizning navbatingiz emas.")
        hand = self.hands[str(user_id)]
        if card_index < 0 or card_index >= len(hand):
            raise ValueError("Karta topilmadi.")
        card = hand[card_index]
        if not can_play(card, self.top, self.active_color):
            raise ValueError("Bu kartani tashlab bo‘lmaydi.")
        if card["value"] == "wild4":
            # UNO rule: Wild Draw Four is legal only when player has no card of active color.
            if any(c["color"] == self.active_color for i, c in enumerate(hand) if i != card_index):
                raise ValueError("Wild +4 faqat mos rangdagi karta bo‘lmaganda ishlatiladi.")
        if card["color"] == "wild":
            if chosen_color not in COLORS:
                raise ValueError("Wild karta uchun rang tanlang.")
        played = hand.pop(card_index)
        self.discard.append(played)
        self.uno_pending = [int(user_id)] if len(hand) == 1 else []
        if len(hand) == 0:
            self.status = "finished"
            self.winner = int(user_id)
            return
        if played["color"] == "wild":
            self.active_color = chosen_color
        else:
            self.active_color = played["color"]
        value = played["value"]
        if value == "skip":
            self.next_turn(2)
        elif value == "reverse":
            self.direction *= -1
            if len(self.players) == 2:
                self.next_turn(2)
            else:
                self.next_turn(1)
        elif value == "draw2":
            self.next_turn(1)
            target = self.current_player()
            for _ in range(2):
                self.draw_one(target["id"])
            self.next_turn(1)
        elif value == "wild4":
            self.next_turn(1)
            target = self.current_player()
            for _ in range(4):
                self.draw_one(target["id"])
            self.next_turn(1)
        else:
            self.next_turn(1)

    def draw(self, user_id):
        if self.status != "playing" or str(self.current_player()["id"]) != str(user_id):
            raise ValueError("Hozir sizning navbatingiz emas.")
        self.draw_one(user_id)
        self.next_turn(1)
        self.uno_pending = []

    def call_uno(self, user_id):
        if str(user_id) not in self.hands:
            raise ValueError("O‘yinchi topilmadi.")
        if len(self.hands[str(user_id)]) != 1:
            raise ValueError("UNO faqat bitta karta qolganda aytiladi.")
        self.uno_pending = []
        return True
