"""
Clasificador conceptual de fuerza de mano postflop.

No es un evaluador exacto de equity — categoriza la mano por su "tipo conceptual"
(top pair, overpair, draw, etc.), que es lo que importa para tomar decisiones.
"""

from dataclasses import dataclass
from itertools import combinations
from typing import List, Optional
from core.models import Card, RANK_VAL


# Categorías de fuerza, en orden de poder
HAND_TIERS = [
    'air',                  # nada, no draw
    'underpair',            # par debajo del board
    'weak_draw',            # gutshot solo, backdoor
    'middle_pair',          # pareja media del board
    'second_pair',          # segundo par
    'weak_top_pair',        # top pair weak kicker
    'strong_draw',          # OESD o FD nut
    'top_pair_good_kicker', # TPGK
    'overpair',             # AA/KK/QQ overpair al board
    'top_pair_top_kicker',  # TPTK
    'combo_draw',           # FD + OESD o similar
    'two_pair',             # two pair
    'set',                  # trips with pocket pair
    'trips',                # trips with board pair
    'straight',             # made straight
    'flush',                # made flush
    'full_house',           # full house
    'quads',                # 4 de un kind
    'straight_flush',       # str8 flush
]

TIER_RANK = {t: i for i, t in enumerate(HAND_TIERS)}


@dataclass
class HandStrength:
    tier: str
    description: str
    is_made_hand: bool         # par o mejor
    is_strong_made: bool       # 2pair+
    has_draw: bool
    draw_type: Optional[str]   # 'flush_draw', 'oesd', 'gutshot', 'combo', None
    n_outs_approx: int         # approx outs si hay draw
    can_value_bet: bool        # puede pedir value bets razonables
    can_bluff_catch: bool      # bluff catcher pero no value

    @property
    def power(self) -> int:
        return TIER_RANK.get(self.tier, 0)


def evaluate_hand(hole_cards: List[Card], board: List[Card]) -> HandStrength:
    """
    Categoriza la fuerza conceptual de hole_cards + board.
    """
    if not hole_cards or len(hole_cards) != 2 or not board:
        return HandStrength('air', 'No data', False, False, False, None, 0, False, False)

    hc = hole_cards
    bc = board
    all_cards = hc + bc
    all_vals = sorted([c.value for c in all_cards], reverse=True)
    board_vals = sorted([c.value for c in bc], reverse=True)
    board_ranks = [c.rank for c in bc]
    hero_ranks = {c.rank for c in hc}

    # Contar cuántas de cada rank
    rank_counts = {}
    for c in all_cards:
        rank_counts[c.rank] = rank_counts.get(c.rank, 0) + 1

    # Contar palos
    suit_counts = {}
    for c in all_cards:
        suit_counts[c.suit] = suit_counts.get(c.suit, 0) + 1

    # ¿Es par bolsillo?
    is_pocket_pair = hc[0].rank == hc[1].rank
    pocket_val = RANK_VAL[hc[0].rank] if is_pocket_pair else None

    # Detección de made hands
    # Cuatro iguales
    if any(count == 4 and rank in hero_ranks for rank, count in rank_counts.items()):
        return HandStrength('quads', 'Cuádruple', True, True, False, None, 0, True, False)

    # Full house: 3 + 2
    triples = [r for r, c in rank_counts.items() if c == 3]
    pairs_in_combined = [r for r, c in rank_counts.items() if c == 2]
    if triples and pairs_in_combined and (
        any(r in hero_ranks for r in triples) or any(r in hero_ranks for r in pairs_in_combined)
    ):
        return HandStrength('full_house', 'Full house', True, True, False, None, 0, True, False)

    # Flush check
    flush_suit = None
    for suit, count in suit_counts.items():
        if count >= 5:
            flush_suit = suit
            break
    if flush_suit and any(c.suit == flush_suit for c in hc):
        flush_cards = sorted([c.value for c in all_cards if c.suit == flush_suit], reverse=True)
        if _has_straight_flush_with_hole(hc, bc, flush_suit):
            return HandStrength('straight_flush', 'Escalera de color', True, True, False, None, 0, True, False)
        return HandStrength('flush', 'Color', True, True, False, None, 0, True, False)

    # Straight check
    if _has_straight_with_hole(hc, bc):
        return HandStrength('straight', 'Escalera', True, True, False, None, 0, True, False)

    # Trips
    if triples and any(r in hero_ranks for r in triples):
        triple_rank = triples[0]
        if is_pocket_pair and hc[0].rank == triple_rank:
            return HandStrength('set', f'Set de {triple_rank}', True, True, False, None, 0, True, False)
        return HandStrength('trips', f'Trips de {triple_rank}', True, True, False, None, 0, True, False)

    # Two pair
    if len(pairs_in_combined) >= 2 and any(r in hero_ranks for r in pairs_in_combined):
        return HandStrength('two_pair', 'Dos pares', True, True, False, None, 0, True, False)

    # One pair scenarios
    hero_pairs = []
    for hole_card in hc:
        if hole_card.rank in board_ranks:
            hero_pairs.append(hole_card.rank)

    has_pair_via_hole = len(hero_pairs) > 0

    if is_pocket_pair:
        if pocket_val > max(board_vals):
            tier = 'overpair'
            desc = f'Overpair {hc[0].rank}{hc[0].rank}'
            can_value = True
        elif pocket_val < min(board_vals):
            tier = 'underpair'
            desc = f'Underpair {hc[0].rank}{hc[0].rank}'
            can_value = False
        else:
            tier = 'middle_pair'
            desc = f'Pocket pair medio ({hc[0].rank}{hc[0].rank})'
            can_value = False

        draw = _check_draws(hc, bc)
        return HandStrength(
            tier=tier, description=desc,
            is_made_hand=True, is_strong_made=False,
            has_draw=draw['has_draw'], draw_type=draw['type'],
            n_outs_approx=draw['outs'],
            can_value_bet=can_value, can_bluff_catch=True
        )

    if has_pair_via_hole:
        paired_rank = hero_pairs[0]
        paired_val = RANK_VAL[paired_rank]
        sorted_board_vals = sorted(board_vals, reverse=True)

        if paired_val == sorted_board_vals[0]:
            # Top pair — clasificar kicker
            kicker = max(c.value for c in hc if c.rank != paired_rank)
            if kicker >= RANK_VAL['Q']:
                if kicker >= RANK_VAL['A']:
                    tier = 'top_pair_top_kicker'
                    desc = f'Top pair top kicker'
                else:
                    tier = 'top_pair_good_kicker'
                    desc = f'TPGK'
            elif kicker >= RANK_VAL['T']:
                tier = 'top_pair_good_kicker'
                desc = f'Top pair decent kicker'
            else:
                tier = 'weak_top_pair'
                desc = f'Top pair weak kicker'
            can_value = tier in ('top_pair_top_kicker', 'top_pair_good_kicker')
        elif len(sorted_board_vals) > 1 and paired_val == sorted_board_vals[1]:
            tier = 'second_pair'
            desc = 'Second pair'
            can_value = False
        else:
            tier = 'middle_pair'
            desc = 'Pair bajo / middle'
            can_value = False

        draw = _check_draws(hc, bc)
        return HandStrength(
            tier=tier, description=desc,
            is_made_hand=True, is_strong_made=False,
            has_draw=draw['has_draw'], draw_type=draw['type'],
            n_outs_approx=draw['outs'],
            can_value_bet=can_value, can_bluff_catch=True
        )

    # Sin par: ver draws
    draw = _check_draws(hc, bc)
    if draw['type'] == 'combo':
        return HandStrength('combo_draw', 'Combo draw (FD+OESD)', False, False, True, 'combo', draw['outs'], False, True)
    if draw['type'] == 'flush_draw':
        is_nut = any(c.rank == 'A' and c.suit == draw.get('suit') for c in hc)
        if is_nut:
            return HandStrength('strong_draw', 'Nut flush draw', False, False, True, 'flush_draw', 9, False, True)
        return HandStrength('strong_draw', 'Flush draw', False, False, True, 'flush_draw', 9, False, True)
    if draw['type'] == 'oesd':
        return HandStrength('strong_draw', 'Open-ended straight draw', False, False, True, 'oesd', 8, False, True)
    if draw['type'] == 'gutshot':
        return HandStrength('weak_draw', 'Gutshot', False, False, True, 'gutshot', 4, False, False)

    # Air
    overcards = sum(1 for c in hc if c.value > max(board_vals))
    if overcards == 2:
        return HandStrength('air', 'Two overcards', False, False, False, None, 6, False, False)
    return HandStrength('air', 'Aire', False, False, False, None, 0, False, False)


def _is_straight(vals: List[int]) -> bool:
    """¿Hay una escalera en estos valores?"""
    unique_vals = sorted(set(vals), reverse=True)
    # Wheel: A-2-3-4-5
    if RANK_VAL['A'] in unique_vals:
        wheel_check = [RANK_VAL['5'], RANK_VAL['4'], RANK_VAL['3'], RANK_VAL['2'], RANK_VAL['A']]
        if all(v in unique_vals for v in wheel_check):
            return True
    # straight normal: 5 consecutivos
    for i in range(len(unique_vals) - 4):
        if unique_vals[i] - unique_vals[i+4] == 4:
            return True
    return False


def _has_straight_with_hole(hc: List[Card], bc: List[Card]) -> bool:
    """True si Hero forma escalera usando al menos una carta propia."""
    hero_cards = set(hc)
    for combo in combinations(hc + bc, 5):
        if not any(c in hero_cards for c in combo):
            continue
        if _is_straight([c.value for c in combo]):
            return True
    return False


def _has_straight_flush_with_hole(hc: List[Card], bc: List[Card], suit: str) -> bool:
    suited_cards = [c for c in hc + bc if c.suit == suit]
    hero_cards = set(hc)
    for combo in combinations(suited_cards, 5):
        if not any(c in hero_cards for c in combo):
            continue
        if _is_straight([c.value for c in combo]):
            return True
    return False


def _check_draws(hc: List[Card], bc: List[Card]) -> dict:
    """Detecta flush draws, OESD, gutshots."""
    if len(bc) >= 5:
        return {'has_draw': False, 'type': None, 'outs': 0}

    all_cards = hc + bc
    all_vals = sorted(set([c.value for c in all_cards]), reverse=True)
    suit_counts = {}
    for c in all_cards:
        suit_counts[c.suit] = suit_counts.get(c.suit, 0) + 1

    has_flush_draw = any(v == 4 for v in suit_counts.values())
    flush_suit = next((s for s, v in suit_counts.items() if v == 4), None)

    is_oesd = False
    is_gutshot = False

    # Check all 5-windows including A-low
    extended_vals = set(all_vals)
    if RANK_VAL['A'] in extended_vals:
        extended_vals.add(-1)  # A puede ser 1

    for low in range(-1, RANK_VAL['A'] - 3):
        window = set(range(low, low + 5))
        present = window & extended_vals
        if len(present) == 4:
            missing = window - present
            missing_val = list(missing)[0]
            sorted_window = sorted(window)
            if missing_val in (sorted_window[0], sorted_window[-1]) and len(present) == 4:
                consec = sorted([v for v in present])
                if consec[-1] - consec[0] == 3:
                    is_oesd = True
            else:
                is_gutshot = True

    # Combo draw: flush draw + straight draw
    if has_flush_draw and (is_oesd or is_gutshot):
        return {'has_draw': True, 'type': 'combo', 'outs': 15, 'suit': flush_suit}
    if has_flush_draw:
        return {'has_draw': True, 'type': 'flush_draw', 'outs': 9, 'suit': flush_suit}
    if is_oesd:
        return {'has_draw': True, 'type': 'oesd', 'outs': 8}
    if is_gutshot:
        return {'has_draw': True, 'type': 'gutshot', 'outs': 4}
    return {'has_draw': False, 'type': None, 'outs': 0}
