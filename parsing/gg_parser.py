"""
Parser de hand histories de GGPoker, versión 2.
Devuelve objetos Hand del módulo core.models.
"""

import re
from datetime import datetime
from typing import List, Optional
from core.models import Hand, Action, PlayerSeat, Card, position_label_6max


HAND_HEADER_RE = re.compile(
    r"Poker Hand #(?P<hand_id>\w+):\s+Hold'em No Limit \(\$(?P<sb>[\d.]+)/\$(?P<bb>[\d.]+)\)\s+-\s+(?P<dt>[\d/]+ [\d:]+)"
)
TABLE_RE = re.compile(
    r"Table '(?P<table>[^']+)'\s+(?P<max>\d+)-max\s+Seat #(?P<btn>\d+) is the button"
)
SEAT_RE = re.compile(r"Seat (?P<seat>\d+): (?P<player>\S+) \(\$(?P<stack>[\d.]+) in chips\)")
POST_RE = re.compile(r"(?P<player>\S+): posts (?P<kind>small blind|big blind|ante) \$(?P<amt>[\d.]+)")
STRADDLE_RE = re.compile(r"(?P<player>\S+): straddle \$(?P<amt>[\d.]+)(?P<allin>\s+and is all-in)?")
DEALT_RE = re.compile(r"Dealt to (?P<player>\S+)(?: \[(?P<cards>[^\]]+)\])?")
ACTION_RE = re.compile(
    r"(?P<player>\S+): (?P<act>folds|checks|calls|bets|raises)"
    r"(?:\s+\$(?P<amt>[\d.]+))?(?:\s+to\s+\$(?P<to>[\d.]+))?(?P<allin>\s+and is all-in)?"
)
UNCALLED_RE = re.compile(r"Uncalled bet \(\$(?P<amt>[\d.]+)\) returned to (?P<player>\S+)")
SHOWS_RE = re.compile(r"(?P<player>\S+): shows \[(?P<cards>[^\]]+)\]")
COLLECTED_RE = re.compile(r"(?P<player>\S+) collected \$(?P<amt>[\d.]+) from pot")
RAKE_RE = re.compile(r"Total pot \$(?P<pot>[\d.]+) \| Rake \$(?P<rake>[\d.]+)")
BOARD_RE = re.compile(r"Board \[(?P<cards>[^\]]+)\]")
STREET_FLOP_RE = re.compile(r"\*\*\* FLOP \*\*\* \[(?P<cards>[^\]]+)\]")
STREET_TURN_RE = re.compile(r"\*\*\* TURN \*\*\* \[[^\]]+\]\s+\[(?P<card>[^\]]+)\]")
STREET_RIVER_RE = re.compile(r"\*\*\* RIVER \*\*\* \[[^\]]+\]\s+\[(?P<card>[^\]]+)\]")


def split_hands(text: str) -> List[str]:
    blocks = []
    current = []
    for line in text.splitlines():
        if line.startswith("Poker Hand #") and current:
            blocks.append("\n".join(current))
            current = [line]
        else:
            current.append(line)
    if current:
        blocks.append("\n".join(current))
    return [b for b in blocks if b.strip().startswith("Poker Hand #")]


def parse_cards(s: str) -> List[Card]:
    """Parsea 'Ah Kd' o 'Ah Kd Qs'."""
    return [Card.from_str(tok) for tok in s.split()]


def parse_hand(block: str) -> Optional[Hand]:
    """Parsea un bloque y devuelve un Hand."""
    lines = block.splitlines()
    if not lines:
        return None

    m = HAND_HEADER_RE.search(lines[0])
    if not m:
        return None

    hand = Hand(
        hand_id=m.group('hand_id'),
        site='GGPoker',
        sb=float(m.group('sb')),
        bb=float(m.group('bb')),
        datetime=datetime.strptime(m.group('dt'), "%Y/%m/%d %H:%M:%S"),
        raw_text=block.strip(),
    )

    street = 'preflop'
    invested = {}
    street_invested = {}

    def add_invest(player, amount):
        invested[player] = invested.get(player, 0) + amount
        street_invested[player] = street_invested.get(player, 0) + amount

    def add_raise_invest(player, total, fallback_amount):
        previous = street_invested.get(player, 0.0)
        amount_put_now = total - previous
        if amount_put_now <= 0:
            amount_put_now = fallback_amount
        add_invest(player, amount_put_now)

    for line in lines[1:]:
        line = line.rstrip()
        if not line:
            continue

        m = TABLE_RE.search(line)
        if m:
            hand.table = m.group('table')
            hand.max_players = int(m.group('max'))
            hand.btn_seat = int(m.group('btn'))
            continue

        m = SEAT_RE.match(line)
        if m and street == 'preflop' and 'posts' not in line:
            hand.seats.append(PlayerSeat(
                seat=int(m.group('seat')),
                player=m.group('player'),
                stack=float(m.group('stack')),
            ))
            continue

        m = POST_RE.match(line)
        if m:
            add_invest(m.group('player'), float(m.group('amt')))
            continue

        m = STRADDLE_RE.match(line)
        if m and street == 'preflop':
            player = m.group('player')
            amt = float(m.group('amt'))
            # GGPoker puede emitir doble línea de straddle: una parcial y luego
            # el total all-in. Tomamos la diferencia para no sobrecontar.
            prev = street_invested.get(player, 0.0)
            delta = amt - prev if amt >= prev else amt
            if delta > 0:
                add_invest(player, delta)
            total = max(prev, amt)
            hand.preflop_actions.append(Action(
                player=player,
                action='raises',
                amount=delta if delta > 0 else 0.0,
                total=total,
                allin=bool(m.group('allin')),
                street='preflop',
            ))
            continue

        if line.startswith('*** HOLE CARDS ***'):
            street = 'preflop'
            continue
        if line.startswith('*** FLOP ***'):
            street = 'flop'
            street_invested = {}
            fm = STREET_FLOP_RE.match(line)
            if fm:
                hand.flop = parse_cards(fm.group('cards'))
            continue
        if line.startswith('*** TURN ***'):
            street = 'turn'
            street_invested = {}
            tm = STREET_TURN_RE.match(line)
            if tm:
                hand.turn = Card.from_str(tm.group('card'))
            continue
        if line.startswith('*** RIVER ***'):
            street = 'river'
            street_invested = {}
            rm = STREET_RIVER_RE.match(line)
            if rm:
                hand.river = Card.from_str(rm.group('card'))
            continue
        if line.startswith('*** SHOWDOWN ***') or line.startswith('*** SUMMARY ***'):
            street = 'showdown'
            continue

        m = DEALT_RE.match(line)
        if m and m.group('cards'):
            hand.hero = m.group('player')
            hand.hero_cards = parse_cards(m.group('cards'))
            continue

        m = ACTION_RE.match(line)
        if m and street in ('preflop', 'flop', 'turn', 'river'):
            act = Action(
                player=m.group('player'),
                action=m.group('act'),
                amount=float(m.group('amt') or 0),
                total=float(m.group('to') or 0) or float(m.group('amt') or 0),
                allin=bool(m.group('allin')),
                street=street,
            )
            getattr(hand, f'{street}_actions').append(act)

            if act.action == 'calls':
                add_invest(act.player, act.amount)
            elif act.action == 'bets':
                add_invest(act.player, act.amount)
            elif act.action == 'raises':
                add_raise_invest(act.player, act.total, act.amount)
            continue

        m = UNCALLED_RE.match(line)
        if m:
            returned = float(m.group('amt'))
            player = m.group('player')
            invested[player] = invested.get(player, 0) - returned
            street_invested[player] = max(0.0, street_invested.get(player, 0.0) - returned)
            continue

        m = SHOWS_RE.match(line)
        if m:
            hand.shows[m.group('player')] = parse_cards(m.group('cards'))
            continue

        m = COLLECTED_RE.match(line)
        if m:
            p = m.group('player')
            hand.collected[p] = hand.collected.get(p, 0) + float(m.group('amt'))
            continue

        m = RAKE_RE.search(line)
        if m:
            hand.pot = float(m.group('pot'))
            hand.rake = float(m.group('rake'))
            continue

        m = BOARD_RE.search(line)
        if m and not hand.river:  # board final
            # Solo lo usamos si no parseamos calle por calle
            pass

    # Asignar posiciones
    _assign_positions(hand)

    # Calcular neto
    if hand.hero:
        hand.hero_invested = invested.get(hand.hero, 0.0)
        hand.hero_net = hand.collected.get(hand.hero, 0.0) - hand.hero_invested

    return hand


def _assign_positions(hand: Hand):
    """Asigna posición a cada PlayerSeat según seat y botón."""
    if not hand.seats:
        return

    seats = sorted(hand.seats, key=lambda s: s.seat)
    btn_seat = hand.btn_seat
    seat_nums = [s.seat for s in seats]

    # Si el btn_seat no está, usar el seat más cercano por encima
    if btn_seat not in seat_nums:
        for s in seat_nums:
            if s >= btn_seat:
                btn_seat = s
                break
        else:
            btn_seat = seat_nums[0]

    btn_idx = seat_nums.index(btn_seat)
    n = len(seats)

    # Ordenamos desde BTN: BTN, SB, BB, UTG, MP, CO
    ordered = [seats[(btn_idx + i) % n] for i in range(n)]

    for i, seat in enumerate(ordered):
        seat.position = position_label_6max(i, n)


def parse_file(filepath: str) -> List[Hand]:
    with open(filepath, 'r', encoding='utf-8') as f:
        text = f.read()
    blocks = split_hands(text)
    hands = []
    for b in blocks:
        try:
            h = parse_hand(b)
            if h:
                hands.append(h)
        except Exception as e:
            print(f"Error parsing hand: {e}")
    return hands
