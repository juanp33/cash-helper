"""Rangos ponderados por combos/frecuencias y filtros postflop.

Esto no es un solver. Es una capa pedagógica más realista que una lista plana:
preserva frecuencias mixed, ajusta por perfil del pool y filtra el rango según
board + acción + sizing.
"""

from typing import Dict, Iterable, List, Tuple
from core.models import Card
from core.hand_strength import evaluate_hand
from core.equity import hand_label_to_combos, equity_vs_hand


WeightedRange = Dict[str, float]


LOOSE_EXTRA_HANDS = [
    'A9o', 'A8o', 'A7o', 'A6o', 'A5o', 'KJo', 'KTo', 'QJo', 'QTo',
    'JTo', 'T9o', '98s', '87s', '76s', '65s', '54s', '44', '33', '22',
    'K9s', 'Q9s', 'J9s', 'T8s', '97s',
]


def weighted_from_range_dict(range_dict: dict, profile: dict = None) -> WeightedRange:
    profile = profile or {}
    looseness = profile.get('preflop_looseness', 1.0)
    out: WeightedRange = {}

    for key, hands in range_dict.items():
        if key in ('mixed_freq', '_mixed_actions') or not isinstance(hands, list):
            continue
        base_weight = _role_weight(key)
        for hand in hands:
            out[hand] = max(out.get(hand, 0.0), base_weight)

    for hand, freq in (range_dict.get('mixed_freq') or {}).items():
        if isinstance(freq, dict):
            freq = freq.get('freq', 50)
        out[hand] = max(out.get(hand, 0.0), max(0.05, min(1.0, float(freq) / 100.0)))

    if looseness > 1.05:
        extra_weight = min(0.45, (looseness - 1.0) * 0.7)
        for hand in LOOSE_EXTRA_HANDS:
            out[hand] = max(out.get(hand, 0.0), extra_weight)

    return {hand: min(weight, 1.0) for hand, weight in out.items() if weight > 0}


def labels_from_weighted(weighted: WeightedRange, min_weight: float = 0.05) -> List[str]:
    return [h for h, w in weighted.items() if w >= min_weight]


def filter_by_action(weighted: WeightedRange, board: List[Card], action: str,
                     size_pct: float = None, profile: dict = None) -> WeightedRange:
    """Filtra pesos según cómo esa acción representa fuerza en el pool."""
    if not weighted or not board:
        return dict(weighted)

    profile = profile or {}
    call_station = profile.get('call_station', 1.0)
    bluff_mult = profile.get('aggression_bluff', 1.0)
    fold_to_pressure = profile.get('fold_to_pressure', 1.0)
    size_mult = _size_pressure(size_pct)

    filtered: WeightedRange = {}
    for label, weight in weighted.items():
        strength = _label_strength(label, board)
        keep = _keep_probability(strength.tier, strength.has_draw, action)

        if action in ('bets', 'raises'):
            if strength.tier == 'air':
                keep *= bluff_mult
            elif strength.has_draw and not strength.is_made_hand:
                keep *= (0.75 + 0.25 * bluff_mult)
            if size_mult > 1 and strength.tier in ('air', 'middle_pair', 'second_pair', 'weak_top_pair'):
                keep /= size_mult
        elif action == 'calls':
            keep *= call_station
            if size_mult > 1 and strength.tier in ('air', 'middle_pair', 'second_pair', 'weak_top_pair'):
                keep /= (size_mult * fold_to_pressure)
        elif action == 'folds':
            keep = 1.0 - min(0.95, keep)

        new_weight = weight * max(0.0, min(1.0, keep))
        if new_weight >= 0.03:
            filtered[label] = new_weight

    return filtered or dict(weighted)


def equity_vs_weighted_range(hero_cards: List[Card], weighted: WeightedRange,
                             board: List[Card], max_labels: int = 70,
                             max_combos_per_label: int = 6,
                             max_runouts_per_combo: int = 120) -> dict:
    blocked = {(c.rank, c.suit) for c in hero_cards + board}
    labels = sorted(weighted.items(), key=lambda item: item[1], reverse=True)[:max_labels]
    total_weight = 0.0
    hero_total = 0.0
    villain_total = 0.0
    tie_total = 0.0
    samples = 0

    for label, label_weight in labels:
        valid_combos = [
            combo for combo in hand_label_to_combos(label)
            if (combo[0].rank, combo[0].suit) not in blocked
            and (combo[1].rank, combo[1].suit) not in blocked
        ]
        combos = valid_combos[:max_combos_per_label]
        if not combos:
            continue
        # Each sampled combo represents an equal slice of the available combos
        # for this label, so offsuit hands naturally weigh more than suited hands.
        combo_weight = label_weight * len(valid_combos) / len(combos)
        for v1, v2 in combos:
            h, v, t = equity_vs_hand(hero_cards, [v1, v2], board,
                                     max_runouts=max_runouts_per_combo)
            hero_total += h * combo_weight
            villain_total += v * combo_weight
            tie_total += t * combo_weight
            total_weight += combo_weight
            samples += 1

    if total_weight <= 0:
        return {'hero': 0.5, 'villain': 0.5, 'tie': 0.0, 'samples': 0, 'weight': 0.0}

    return {
        'hero': hero_total / total_weight,
        'villain': villain_total / total_weight,
        'tie': tie_total / total_weight,
        'samples': samples,
        'weight': round(total_weight, 2),
    }


def _role_weight(role: str) -> float:
    if role in ('value', 'call', '3bet_value', '4bet_value', '5bet_jam'):
        return 1.0
    if role in ('bluff', '3bet_bluff', '4bet_bluff'):
        return 0.75
    if role == 'mixed':
        return 0.5
    return 0.8


def _label_strength(label: str, board: List[Card]):
    combos = hand_label_to_combos(label)
    board_set = {(c.rank, c.suit) for c in board}
    for c1, c2 in combos:
        if (c1.rank, c1.suit) in board_set or (c2.rank, c2.suit) in board_set:
            continue
        return evaluate_hand([c1, c2], board)
    return evaluate_hand([], board)


def _keep_probability(tier: str, has_draw: bool, action: str) -> float:
    strong = {'two_pair', 'set', 'trips', 'straight', 'flush', 'full_house', 'quads', 'straight_flush'}
    top = {'top_pair_good_kicker', 'top_pair_top_kicker', 'overpair'}
    medium = {'weak_top_pair', 'second_pair', 'middle_pair', 'underpair'}

    if action in ('bets', 'raises'):
        if tier in strong: return 1.0
        if tier in top: return 0.82
        if has_draw: return 0.68
        if tier in medium: return 0.34
        return 0.16
    if action == 'calls':
        if tier in strong: return 0.88
        if tier in top: return 0.92
        if has_draw: return 0.86
        if tier in medium: return 0.66
        return 0.22
    if action == 'checks':
        if tier in strong: return 0.55
        if tier in top: return 0.72
        if has_draw: return 0.72
        if tier in medium: return 0.86
        return 1.0
    return 1.0


def _size_pressure(size_pct: float) -> float:
    if not size_pct:
        return 1.0
    if size_pct < 40:
        return 0.8
    if size_pct < 75:
        return 1.0
    if size_pct < 110:
        return 1.25
    return 1.55
