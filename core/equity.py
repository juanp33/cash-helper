"""
Cálculo de equity mano vs mano y mano vs rango.

Enumeración exhaustiva: para flop simulamos todas las combinaciones de turn+river,
para turn solo river, para river es determinístico.
"""

from itertools import combinations
from typing import List, Tuple, Dict, Optional
from core.models import Card, RANK_VAL
from core.evaluator import evaluate_7card


# Pre-generamos el deck
ALL_CARDS = []
for rank in '23456789TJQKA':
    for suit in 'shdc':
        ALL_CARDS.append(Card(rank=rank, suit=suit))


def _remaining_deck(used: List[Card]) -> List[Card]:
    """Cartas que quedan después de descartar las usadas."""
    used_set = set((c.rank, c.suit) for c in used)
    return [c for c in ALL_CARDS if (c.rank, c.suit) not in used_set]


# ============================================================
# EQUITY: mano vs mano
# ============================================================

def equity_vs_hand(hero_cards: List[Card], villain_cards: List[Card],
                   board: List[Card], max_runouts: int = 1000) -> Tuple[float, float, float]:
    """
    Equity de Hero vs Villain dado un board.
    Returns: (hero_win_pct, villain_win_pct, tie_pct)

    Para flop: enumera todos los turn+river (1081 combos)
    Para turn: enumera todos los rivers (46 combos)
    Para preflop: usa Monte Carlo si max_runouts está limitado
    """
    used = hero_cards + villain_cards + board
    remaining = _remaining_deck(used)

    cards_needed = 5 - len(board)
    if cards_needed <= 0:
        return _showdown(hero_cards, villain_cards, board)

    # Calcular total de combinaciones
    from math import comb
    total_combos = comb(len(remaining), cards_needed)

    if total_combos <= max_runouts:
        # Enumeración completa
        wins = ties = total = 0
        for runout in combinations(remaining, cards_needed):
            full_board = board + list(runout)
            h, v, t = _showdown(hero_cards, villain_cards, full_board)
            wins += h
            ties += t
            total += 1
        if total == 0:
            return (0.5, 0.5, 0)
        return (wins / total, (total - wins - ties) / total, ties / total)
    else:
        # Monte Carlo
        import random
        random.seed(42)
        wins = ties = 0
        for _ in range(max_runouts):
            runout = random.sample(remaining, cards_needed)
            full_board = board + runout
            h, v, t = _showdown(hero_cards, villain_cards, full_board)
            wins += h
            ties += t
        return (wins / max_runouts, (max_runouts - wins - ties) / max_runouts, ties / max_runouts)


def _showdown(hero: List[Card], villain: List[Card], board: List[Card]) -> Tuple[int, int, int]:
    """Devuelve (hero_wins, villain_wins, tie) como flags 0/1."""
    h_val = evaluate_7card(hero + board)
    v_val = evaluate_7card(villain + board)
    if h_val > v_val: return (1, 0, 0)
    if v_val > h_val: return (0, 1, 0)
    return (0, 0, 1)


# ============================================================
# EQUITY: mano vs rango
# ============================================================

def hand_label_to_combos(label: str) -> List[Tuple[Card, Card]]:
    """
    Convierte 'AKs' a [(Ah, Kh), (Ad, Kd), ...] etc.
    Retorna todas las combos válidas.
    """
    suits = 'shdc'
    if len(label) == 2:  # par
        r = label[0]
        combos = []
        for i in range(4):
            for j in range(i+1, 4):
                combos.append((Card(r, suits[i]), Card(r, suits[j])))
        return combos
    if len(label) == 3:
        r1, r2 = label[0], label[1]
        if label[2] == 's':
            return [(Card(r1, s), Card(r2, s)) for s in suits]
        # offsuit: 12 combos
        combos = []
        for s1 in suits:
            for s2 in suits:
                if s1 != s2:
                    combos.append((Card(r1, s1), Card(r2, s2)))
        return combos
    return []


def range_to_combos(range_labels: List[str], blocked: List[Card] = None) -> List[Tuple[Card, Card]]:
    """Convierte un rango de manos abstractas en combos concretos, excluyendo los bloqueados."""
    blocked_set = set((c.rank, c.suit) for c in (blocked or []))
    out = []
    for label in range_labels:
        for combo in hand_label_to_combos(label):
            c1, c2 = combo
            if (c1.rank, c1.suit) in blocked_set: continue
            if (c2.rank, c2.suit) in blocked_set: continue
            out.append(combo)
    return out


def equity_vs_range(hero_cards: List[Card], villain_range: List[str],
                    board: List[Card], max_samples: int = 60,
                    max_runouts_per_combo: int = 200) -> Dict:
    """
    Equity de Hero vs un rango.
    Para velocidad limitamos:
    - Cantidad de combos del rango (max_samples)
    - Runouts por combo (max_runouts_per_combo)

    Returns: {'hero': float, 'villain': float, 'tie': float, 'samples': int}
    """
    used = hero_cards + board
    villain_combos = range_to_combos(villain_range, blocked=used)

    if not villain_combos:
        return {'hero': 0.5, 'villain': 0.5, 'tie': 0, 'samples': 0}

    # Si hay muchos combos, muestreamos
    import random
    if len(villain_combos) > max_samples:
        random.seed(42)
        villain_combos = random.sample(villain_combos, max_samples)

    total_hero = total_villain = total_tie = 0.0
    n = 0

    for v1, v2 in villain_combos:
        h, v, t = equity_vs_hand(hero_cards, [v1, v2], board, max_runouts=max_runouts_per_combo)
        total_hero += h
        total_villain += v
        total_tie += t
        n += 1

    if n == 0:
        return {'hero': 0.5, 'villain': 0.5, 'tie': 0, 'samples': 0}

    return {
        'hero': total_hero / n,
        'villain': total_villain / n,
        'tie': total_tie / n,
        'samples': n,
    }


# ============================================================
# EQUITY HEURÍSTICA RÁPIDA — para muestras grandes en muchas manos
# ============================================================

def quick_equity_estimate(hero_cards: List[Card], villain_range: List[str],
                          board: List[Card]) -> float:
    """
    Estimación rápida: solo evalúa equity en el board actual contra una muestra chica del rango.
    Útil para análisis batch de muchas manos.
    """
    result = equity_vs_range(hero_cards, villain_range, board, max_samples=30)
    return result['hero']
