import random
from itertools import combinations
from typing import Optional

RANKS = "23456789TJQKA"
SUITS = "shdc"

VARIANTS = {
    "holdem": {"name": "Texas Hold'em", "hole": 2, "community": 5, "deck": 52},
    "omaha": {"name": "Omaha", "hole": 4, "community": 5, "deck": 52, "hole_pick": 2},
    "draw": {"name": "5-Card Draw", "hole": 5, "community": 0, "deck": 52, "draw": True},
    "short": {"name": "Short Deck (6+)", "hole": 2, "community": 5, "deck": 36},
}

HAND_NAMES = [
    "High Card", "Pair", "Two Pair", "Three of a Kind",
    "Straight", "Flush", "Full House", "Four of a Kind",
    "Straight Flush", "Royal Flush",
]


def make_deck(variant: str) -> list[str]:
    deck = [r + s for r in RANKS for s in SUITS]
    if VARIANTS[variant]["deck"] == 36:
        deck = [c for c in deck if c[0] not in "2345"]
    random.shuffle(deck)
    return deck


def rank_val(r: str) -> int:
    return RANKS.index(r)


def card_rank(c: str) -> str:
    return c[0]


def card_suit(c: str) -> str:
    return c[1]


def best_five(cards: list[str]) -> tuple:
    best = (-1,)
    for combo in combinations(cards, 5):
        score = eval_five(list(combo))
        if score > best:
            best = score
    return best


def eval_five(cards: list[str]) -> tuple:
    ranks = sorted([rank_val(card_rank(c)) for c in cards], reverse=True)
    suits = [card_suit(c) for c in cards]
    counts = {}
    for r in ranks:
        counts[r] = counts.get(r, 0) + 1
    by_count = sorted(counts.items(), key=lambda x: (x[1], x[0]), reverse=True)
    is_flush = len(set(suits)) == 1
    unique = sorted(set(ranks), reverse=True)
    is_straight = False
    straight_high = -1
    if len(unique) == 5:
        if unique[0] - unique[4] == 4:
            is_straight, straight_high = True, unique[0]
        elif unique == [12, 3, 2, 1, 0]:
            is_straight, straight_high = True, 3
    if is_straight and is_flush:
        cat = 9 if straight_high == 12 else 8
        return (cat, straight_high)
    if by_count[0][1] == 4:
        kicker = next(r for r in ranks if r != by_count[0][0])
        return (7, by_count[0][0], kicker)
    if by_count[0][1] == 3 and len(by_count) > 1 and by_count[1][1] == 2:
        return (6, by_count[0][0], by_count[1][0])
    if is_flush:
        return (5,) + tuple(ranks)
    if is_straight:
        return (4, straight_high)
    if by_count[0][1] == 3:
        kickers = sorted([r for r in ranks if r != by_count[0][0]], reverse=True)
        return (3, by_count[0][0]) + tuple(kickers[:2])
    if by_count[0][1] == 2 and len(by_count) > 1 and by_count[1][1] == 2:
        pairs = sorted([by_count[0][0], by_count[1][0]], reverse=True)
        kicker = next(r for r in ranks if r not in pairs)
        return (2, pairs[0], pairs[1], kicker)
    if by_count[0][1] == 2:
        kickers = sorted([r for r in ranks if r != by_count[0][0]], reverse=True)
        return (1, by_count[0][0]) + tuple(kickers[:3])
    return (0,) + tuple(ranks)


def evaluate_hand(hole: list[str], community: list[str], variant: str) -> tuple:
    cfg = VARIANTS[variant]
    if variant == "omaha":
        best = (-1,)
        for h in combinations(hole, cfg.get("hole_pick", 2)):
            for c in combinations(community, 3):
                s = eval_five(list(h) + list(c))
                if s > best:
                    best = s
        return best
    all_cards = hole + community
    if len(all_cards) < 5:
        return (0,)
    return best_five(all_cards)


def hand_label(score: tuple) -> str:
    return HAND_NAMES[min(score[0], len(HAND_NAMES) - 1)]


class Player:
    def __init__(self, pid: str, name: str, chips: int = 1000):
        self.id = pid
        self.name = name
        self.chips = chips
        self.hole: list[str] = []
        self.bet = 0
        self.folded = False
        self.all_in = False
        self.connected = True

    def to_dict(self, hide_hole: bool = True) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "chips": self.chips,
            "bet": self.bet,
            "folded": self.folded,
            "all_in": self.all_in,
            "hole": [] if hide_hole else self.hole,
        }


class PokerRoom:
    def __init__(self, room_id: str, name: str, variant: str, small_blind: int = 10,
                 buy_in: int = 1000, password: Optional[str] = None):
        self.id = room_id
        self.name = name
        self.variant = variant
        self.small_blind = small_blind
        self.big_blind = small_blind * 2
        self.buy_in = buy_in
        self.password = password
        self.players: dict[str, Player] = {}
        self.deck: list[str] = []
        self.community: list[str] = []
        self.pot = 0
        self.stage = "lobby"
        self.dealer_idx = 0
        self.current_idx = 0
        self.current_bet = 0
        self.min_raise = 0
        self.round_bets: dict[str, int] = {}
        self.winners: list[dict] = []
        self.message = ""
        self.draw_phase = False
        self.chat: list[dict] = []
        self.history: list[dict] = []
        self.hand_num = 0
        self.host_id: Optional[str] = None
        self.pending: dict[str, dict] = {}
        self.accepted: dict[str, str] = {}
        self.rejected: set[str] = set()
        self.quick_match = False
        self.open = password is None
        self.acted_this_round: set[str] = set()

    def player_list(self) -> list[Player]:
        return list(self.players.values())

    def active_players(self) -> list[Player]:
        return [p for p in self.player_list() if not p.folded and p.chips >= 0]

    def can_act(self) -> list[Player]:
        return [p for p in self.active_players() if not p.all_in]

    def check_password(self, password: Optional[str]) -> Optional[str]:
        if self.password and self.password != password:
            return "Wrong password"
        return None

    def add_player(self, pid: str, name: str, password: Optional[str] = None) -> Optional[str]:
        err = self.check_password(password)
        if err:
            return err
        if self.stage != "lobby":
            return "Game already started"
        if len(self.players) >= 9:
            return "Room is full"
        if pid in self.players:
            return None
        self.players[pid] = Player(pid, name, self.buy_in)
        if not self.host_id:
            self.host_id = pid
        return None

    def request_join(self, name: str, password: Optional[str] = None, auto: bool = False) -> dict:
        err = self.check_password(password)
        if err:
            return {"error": err}
        if self.stage != "lobby":
            return {"error": "Game already started"}
        if len(self.players) >= 9:
            return {"error": "Room is full"}

        if len(self.players) == 0:
            import uuid
            pid = str(uuid.uuid4())[:8]
            self.players[pid] = Player(pid, name, self.buy_in)
            self.host_id = pid
            return {"player_id": pid, "room_id": self.id}

        if auto and self.quick_match and len(self.players) == 1:
            import uuid
            pid = str(uuid.uuid4())[:8]
            self.players[pid] = Player(pid, name, self.buy_in)
            return {"player_id": pid, "room_id": self.id, "auto_matched": True}

        import uuid
        req_id = str(uuid.uuid4())[:8]
        self.pending[req_id] = {"name": name}
        return {"status": "pending", "request_id": req_id, "room_id": self.id}

    def join_status(self, request_id: str) -> dict:
        if request_id in self.pending:
            return {"status": "pending"}
        if request_id in self.rejected:
            return {"status": "rejected"}
        if request_id in self.accepted:
            return {"status": "accepted", "player_id": self.accepted[request_id], "room_id": self.id}
        return {"status": "not_found"}

    def accept_player(self, host_id: str, request_id: str) -> Optional[str]:
        if host_id != self.host_id:
            return "Not host"
        if request_id not in self.pending:
            return "Request not found"
        if len(self.players) >= 9:
            return "Room is full"
        import uuid
        info = self.pending.pop(request_id)
        pid = str(uuid.uuid4())[:8]
        self.players[pid] = Player(pid, info["name"], self.buy_in)
        self.accepted[request_id] = pid
        return None

    def reject_player(self, host_id: str, request_id: str) -> Optional[str]:
        if host_id != self.host_id:
            return "Not host"
        if request_id in self.pending:
            del self.pending[request_id]
            self.rejected.add(request_id)
        return None

    def add_chat(self, pid: str, text: str) -> Optional[dict]:
        p = self.players.get(pid)
        if not p or not text.strip():
            return None
        from datetime import datetime
        msg = {"name": p.name, "text": text.strip()[:200], "time": datetime.now().strftime("%H:%M")}
        self.chat.append(msg)
        if len(self.chat) > 50:
            self.chat = self.chat[-50:]
        return msg

    def remove_player(self, pid: str):
        if pid in self.players:
            if self.stage == "lobby":
                del self.players[pid]
                if self.host_id == pid:
                    self.host_id = next(iter(self.players), None)
            else:
                self.players[pid].folded = True
                self.players[pid].connected = False

    def start_game(self) -> Optional[str]:
        if len(self.players) < 2:
            return "Need at least 2 players"
        if self.variant not in VARIANTS:
            return "Unknown variant"
        self._new_hand()
        return None

    def _seat_order(self) -> list[Player]:
        pl = self.player_list()
        if not pl:
            return []
        n = len(pl)
        return [pl[(self.dealer_idx + i) % n] for i in range(n)]

    def _new_hand(self):
        self.hand_num += 1
        for p in self.players.values():
            p.hole = []
            p.bet = 0
            p.folded = False
            p.all_in = False
        self.community = []
        self.pot = 0
        self.current_bet = 0
        self.round_bets = {pid: 0 for pid in self.players}
        self.winners = []
        self.draw_phase = False
        self.acted_this_round = set()
        self.deck = make_deck(self.variant)
        order = self._seat_order()
        hole_n = VARIANTS[self.variant]["hole"]
        for p in order:
            p.hole = [self.deck.pop() for _ in range(hole_n)]
        if self.variant == "draw":
            self.stage = "preflop"
            self.current_idx = (self.dealer_idx + 1) % len(order)
            self.message = f"{order[self.current_idx].name}'s turn"
            return
        if len(order) >= 2:
            if len(order) == 2:
                sb, bb = order[0], order[1]
                self.current_idx = 0
            else:
                sb = order[1 % len(order)]
                bb = order[2 % len(order)]
                self.current_idx = (self.dealer_idx + 3) % len(order)
            self._post_blind(sb, self.small_blind)
            self._post_blind(bb, self.big_blind)
            self.current_bet = self.big_blind
            self.min_raise = self.big_blind
            self.message = f"{order[self.current_idx].name}'s turn"
        self.stage = "preflop"

    def _post_blind(self, player: Player, amount: int):
        pay = min(amount, player.chips)
        player.chips -= pay
        player.bet += pay
        self.round_bets[player.id] = pay
        self.pot += pay
        if player.chips == 0:
            player.all_in = True

    def _next_actor(self) -> Optional[Player]:
        order = self._seat_order()
        n = len(order)
        if n == 0:
            return None
        for i in range(1, n + 1):
            idx = (self.current_idx + i) % n
            p = order[idx]
            if p.id in self.players and not p.folded and not p.all_in:
                self.current_idx = idx
                return p
        return None

    def _all_matched(self) -> bool:
        for p in self.can_act():
            if self.round_bets.get(p.id, 0) < self.current_bet:
                return False
        return True

    def action(self, pid: str, act: str, amount: int = 0) -> Optional[str]:
        if self.stage in ("lobby", "showdown"):
            return "No active betting"
        p = self.players.get(pid)
        if not p or p.folded or p.all_in:
            return "Cannot act"
        order = self._seat_order()
        actor = order[self.current_idx] if order else None
        if not actor or actor.id != pid:
            return "Not your turn"

        if act == "fold":
            p.folded = True
            self.acted_this_round.add(pid)
        elif act == "check":
            if self.round_bets.get(pid, 0) < self.current_bet:
                return "Cannot check"
            self.acted_this_round.add(pid)
        elif act == "call":
            need = self.current_bet - self.round_bets.get(pid, 0)
            pay = min(need, p.chips)
            p.chips -= pay
            p.bet += pay
            self.round_bets[pid] = self.round_bets.get(pid, 0) + pay
            self.pot += pay
            if p.chips == 0:
                p.all_in = True
            self.acted_this_round.add(pid)
        elif act in ("raise", "all_in"):
            need = self.current_bet - self.round_bets.get(pid, 0)
            if act == "all_in":
                pay = p.chips
            else:
                total = need + max(amount, self.min_raise)
                pay = min(total, p.chips)
            if pay <= 0:
                return "No chips"
            if act == "raise" and pay <= need:
                return "Raise too small"
            p.chips -= pay
            p.bet += pay
            self.round_bets[pid] = self.round_bets.get(pid, 0) + pay
            self.pot += pay
            if self.round_bets[pid] > self.current_bet:
                self.min_raise = self.round_bets[pid] - self.current_bet
                self.current_bet = self.round_bets[pid]
                self.acted_this_round = {pid}
            else:
                self.acted_this_round.add(pid)
            if p.chips == 0:
                p.all_in = True
        elif act == "draw" and self.variant == "draw" and self.draw_phase:
            discard = min(amount, len(p.hole))
            for _ in range(discard):
                if p.hole:
                    p.hole.pop()
            while len(p.hole) < VARIANTS["draw"]["hole"] and self.deck:
                p.hole.append(self.deck.pop())
            self.draw_phase = False
            self._showdown()
            return None
        else:
            return "Unknown action"

        active = [x for x in self.active_players() if x.connected]
        if len(active) <= 1:
            self._award_pot(active[0] if active else None)
            return None

        if self._all_matched() and self._everyone_acted():
            self._advance_street()
        else:
            nxt = self._next_actor()
            if nxt:
                self.message = f"{nxt.name}'s turn"
        return None

    def _everyone_acted(self) -> bool:
        for p in self.can_act():
            if p.id not in self.acted_this_round:
                return False
        return True

    def _advance_street(self):
        self.acted_this_round = set()
        for pid in self.round_bets:
            self.round_bets[pid] = 0
        self.current_bet = 0
        self.min_raise = self.big_blind
        for p in self.players.values():
            p.bet = 0

        stages = ["preflop", "flop", "turn", "river", "showdown"]
        cfg = VARIANTS[self.variant]
        idx = stages.index(self.stage)

        if self.variant == "draw" and self.stage == "preflop":
            self.draw_phase = True
            self.stage = "draw"
            self.message = "Choose cards to discard (0-5)"
            return

        if self.stage == "preflop" and cfg["community"] > 0:
            self.community.extend([self.deck.pop() for _ in range(3)])
            self.stage = "flop"
            self.message = "Flop"
        elif self.stage == "flop":
            self.community.append(self.deck.pop())
            self.stage = "turn"
            self.message = "Turn"
        elif self.stage == "turn":
            self.community.append(self.deck.pop())
            self.stage = "river"
            self.message = "River"
        else:
            self._showdown()
            return

        order = self._seat_order()
        self.current_idx = (self.dealer_idx + 1) % len(order) if order else 0
        nxt = self._next_actor()
        if nxt:
            self.message = f"{nxt.name}'s turn"

    def _showdown(self):
        self.stage = "showdown"
        contenders = [p for p in self.active_players() if p.connected]
        if not contenders:
            return
        scores = {}
        for p in contenders:
            scores[p.id] = evaluate_hand(p.hole, self.community, self.variant)
        best = max(scores.values())
        win_ids = [pid for pid, s in scores.items() if s == best]
        share = self.pot // len(win_ids)
        self.winners = []
        for pid in win_ids:
            pl = self.players[pid]
            pl.chips += share
            self.winners.append({
                "id": pid,
                "name": pl.name,
                "hand": hand_label(scores[pid]),
                "amount": share,
            })
        self.pot = 0
        self.message = f"Winner: {', '.join(w['name'] for w in self.winners)}"
        for w in self.winners:
            self.history.append({"num": self.hand_num, "winner": w["name"], "hand": w["hand"], "amount": w["amount"]})
        if len(self.history) > 20:
            self.history = self.history[-20:]

    def _award_pot(self, winner: Optional[Player]):
        self.stage = "showdown"
        if winner:
            winner.chips += self.pot
            self.winners = [{"id": winner.id, "name": winner.name, "hand": "Last standing", "amount": self.pot}]
            self.message = f"{winner.name} wins"
            self.history.append({"num": self.hand_num, "winner": winner.name, "hand": "Last standing", "amount": self.winners[0]["amount"]})
        self.pot = 0

    def next_hand(self) -> Optional[str]:
        if self.stage != "showdown":
            return "Finish current hand first"
        self.dealer_idx = (self.dealer_idx + 1) % max(len(self.players), 1)
        self._new_hand()
        return None

    def state_for(self, viewer_id: Optional[str] = None) -> dict:
        order = self._seat_order()
        current = order[self.current_idx].id if order and self.stage not in ("lobby", "showdown") else None
        return {
            "id": self.id,
            "name": self.name,
            "variant": self.variant,
            "variant_name": VARIANTS[self.variant]["name"],
            "stage": self.stage,
            "community": self.community,
            "pot": self.pot,
            "current_bet": self.current_bet,
            "current_player": current,
            "dealer": order[self.dealer_idx].id if order else None,
            "message": self.message,
            "winners": self.winners,
            "draw_phase": self.draw_phase,
            "small_blind": self.small_blind,
            "big_blind": self.big_blind,
            "min_raise": self.min_raise,
            "hand_num": self.hand_num,
            "history": self.history,
            "chat": self.chat,
            "private": bool(self.password),
            "open": self.open,
            "host_id": self.host_id,
            "is_host": viewer_id == self.host_id,
            "pending_joins": [{"id": k, "name": v["name"]} for k, v in self.pending.items()],
            "players": [
                self.players[pid].to_dict(hide_hole=(pid != viewer_id and self.stage != "showdown"))
                for pid in [p.id for p in order]
            ],
            "your_hole": self.players[viewer_id].hole if viewer_id and viewer_id in self.players else [],
        }
