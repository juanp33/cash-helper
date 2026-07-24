"""
Modelos de datos centrales.
Convertimos los dicts del parser en objetos estructurados.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Dict, Optional


# ============================================================
# CARTAS
# ============================================================

RANKS = '23456789TJQKA'
RANK_VAL = {r: i for i, r in enumerate(RANKS)}
RANK_NAMES = {'2':'Two','3':'Three','4':'Four','5':'Five','6':'Six','7':'Seven',
              '8':'Eight','9':'Nine','T':'Ten','J':'Jack','Q':'Queen','K':'King','A':'Ace'}


@dataclass(frozen=True)
class Card:
    rank: str  # '2'-'9', 'T', 'J', 'Q', 'K', 'A'
    suit: str  # 's', 'h', 'd', 'c'

    @classmethod
    def from_str(cls, s: str) -> 'Card':
        """Parsea 'Ah', 'Td', etc."""
        return cls(rank=s[0], suit=s[1])

    def __str__(self):
        return self.rank + self.suit

    @property
    def value(self) -> int:
        return RANK_VAL[self.rank]


def normalize_hand(cards: List) -> str:
    """['Ah', 'Kd'] o [Card, Card] → 'AKo'."""
    if len(cards) != 2:
        return ''
    cs = [Card.from_str(c) if isinstance(c, str) else c for c in cards]
    r1, r2 = cs[0].rank, cs[1].rank
    s1, s2 = cs[0].suit, cs[1].suit
    if r1 == r2:
        return r1 + r2
    if RANK_VAL[r1] < RANK_VAL[r2]:
        r1, r2 = r2, r1
        s1, s2 = s2, s1
    return r1 + r2 + ('s' if s1 == s2 else 'o')


# ============================================================
# POSICIONES
# ============================================================

POSITIONS_6MAX = ['UTG', 'MP', 'CO', 'BTN', 'SB', 'BB']
POSITION_ORDER = {p: i for i, p in enumerate(POSITIONS_6MAX)}


def position_label_6max(seat_offset_from_btn: int, n_players: int) -> str:
    """Asigna etiqueta dado el offset relativo al BTN."""
    if n_players == 6:
        # offsets: BTN=0, SB=1, BB=2, UTG=3, MP=4, CO=5
        mapping = {0: 'BTN', 1: 'SB', 2: 'BB', 3: 'UTG', 4: 'MP', 5: 'CO'}
    elif n_players == 5:
        mapping = {0: 'BTN', 1: 'SB', 2: 'BB', 3: 'UTG', 4: 'CO'}
    elif n_players == 4:
        mapping = {0: 'BTN', 1: 'SB', 2: 'BB', 3: 'CO'}
    elif n_players == 3:
        mapping = {0: 'BTN', 1: 'SB', 2: 'BB'}
    elif n_players == 2:
        mapping = {0: 'BTN', 1: 'BB'}  # heads-up: BTN es SB
    else:
        return f'P{seat_offset_from_btn}'
    return mapping.get(seat_offset_from_btn, '?')


# ============================================================
# ACCIONES
# ============================================================

@dataclass
class Action:
    player: str
    action: str       # 'folds', 'checks', 'calls', 'bets', 'raises', 'posts'
    amount: float = 0.0       # cantidad de la acción (call $X o bet $X)
    total: float = 0.0        # total acumulado en la calle (para raises)
    allin: bool = False
    street: str = 'preflop'   # 'preflop', 'flop', 'turn', 'river'


# ============================================================
# JUGADOR
# ============================================================

@dataclass
class PlayerSeat:
    seat: int
    player: str
    stack: float
    position: Optional[str] = None
    cards: Optional[List[Card]] = None  # solo Hero o players que mostraron


# ============================================================
# MANO COMPLETA
# ============================================================

@dataclass
class Hand:
    hand_id: str
    site: str = 'GGPoker'
    datetime: Optional[datetime] = None
    sb: float = 0.0
    bb: float = 0.0
    table: str = ''
    max_players: int = 6
    btn_seat: int = 0

    seats: List[PlayerSeat] = field(default_factory=list)
    hero: Optional[str] = None
    hero_cards: Optional[List[Card]] = None

    # Acciones por calle
    preflop_actions: List[Action] = field(default_factory=list)
    flop_actions: List[Action] = field(default_factory=list)
    turn_actions: List[Action] = field(default_factory=list)
    river_actions: List[Action] = field(default_factory=list)

    # Cartas comunitarias
    flop: Optional[List[Card]] = None
    turn: Optional[Card] = None
    river: Optional[Card] = None

    # Resultado
    shows: Dict[str, List[Card]] = field(default_factory=dict)
    collected: Dict[str, float] = field(default_factory=dict)
    pot: float = 0.0
    rake: float = 0.0
    hero_net: float = 0.0
    hero_invested: float = 0.0

    # Texto raw original (para exportar a solvers / GTO Wizard)
    raw_text: Optional[str] = None

    # Helpers
    def position_of(self, player: str) -> Optional[str]:
        for s in self.seats:
            if s.player == player:
                return s.position
        return None

    def hero_position(self) -> Optional[str]:
        return self.position_of(self.hero) if self.hero else None

    def hero_hand_label(self) -> str:
        if not self.hero_cards:
            return ''
        return normalize_hand(self.hero_cards)

    def actions_by_street(self, street: str) -> List[Action]:
        return {
            'preflop': self.preflop_actions,
            'flop': self.flop_actions,
            'turn': self.turn_actions,
            'river': self.river_actions,
        }.get(street, [])

    def board_at_street(self, street: str) -> List[Card]:
        if street == 'flop':
            return self.flop or []
        if street == 'turn':
            return (self.flop or []) + ([self.turn] if self.turn else [])
        if street == 'river':
            return (self.flop or []) + ([self.turn] if self.turn else []) + ([self.river] if self.river else [])
        return []

    def hero_saw_street(self, street: str) -> bool:
        """¿Hero llegó vivo a esta calle?"""
        if street == 'preflop':
            return self.hero is not None
        if street == 'flop':
            return self.flop is not None and self._hero_in_at_street('flop')
        if street == 'turn':
            return self.turn is not None and self._hero_in_at_street('turn')
        if street == 'river':
            return self.river is not None and self._hero_in_at_street('river')
        return False

    def _hero_in_at_street(self, street: str) -> bool:
        """¿Hero no foldeó antes de esta calle?"""
        if not self.hero:
            return False
        for prev in ['preflop', 'flop', 'turn']:
            if prev == street:
                break
            for act in self.actions_by_street(prev):
                if act.player == self.hero and act.action == 'folds':
                    return False
        return True

    def preflop_aggressor(self) -> Optional[str]:
        """Último jugador que raiseó preflop (o None si nadie)."""
        last = None
        for act in self.preflop_actions:
            if act.action == 'raises':
                last = act.player
        return last
