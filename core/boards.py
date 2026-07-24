"""
Clasificación de texturas de boards.
Esto es el corazón del análisis postflop conceptual.
"""

from dataclasses import dataclass
from typing import List
from core.models import Card, RANK_VAL


@dataclass
class BoardTexture:
    """Caracterización completa de un flop/turn/river."""
    high_card: str            # rank de la carta más alta
    is_paired: bool           # hay un par en el board
    is_trips: bool            # 3 iguales (raro)
    is_monotone: bool         # 3+ del mismo palo
    is_two_tone: bool         # exactamente 2 del mismo palo
    is_rainbow: bool          # los 3 del flop son palos distintos
    is_connected: bool        # gaps <= 1 entre cartas
    has_straight_draw: bool   # OESD posibles en el rango
    has_flush_draw: bool      # alguien puede tener FD
    is_dry: bool              # pocas draws, no conectado
    is_wet: bool              # muchas draws
    has_face_card: bool       # J, Q, K, o A en el board
    n_high_cards: int         # cuántas son 10+
    n_low_cards: int          # cuántas son 6 o menos
    category: str             # 'dry', 'wet', 'paired', 'monotone', 'low'

    def describe(self) -> str:
        parts = []
        if self.is_monotone: parts.append('monotone')
        elif self.is_two_tone: parts.append('two-tone')
        else: parts.append('rainbow')
        if self.is_paired: parts.append('paired')
        if self.is_trips: parts.append('trips')
        if self.is_connected: parts.append('connected')
        if self.is_dry: parts.append('dry')
        if self.is_wet: parts.append('wet')
        return ' '.join(parts)


def classify_flop(flop: List[Card]) -> BoardTexture:
    """Clasifica un flop. Solo opera con 3 cartas (el flop puro)."""
    if len(flop) != 3:
        return None

    ranks = [c.rank for c in flop]
    suits = [c.suit for c in flop]
    vals = sorted([c.value for c in flop], reverse=True)

    # Paired / trips
    rank_counts = {}
    for r in ranks:
        rank_counts[r] = rank_counts.get(r, 0) + 1
    is_paired = max(rank_counts.values()) >= 2
    is_trips = max(rank_counts.values()) == 3

    # Suits
    suit_counts = {}
    for s in suits:
        suit_counts[s] = suit_counts.get(s, 0) + 1
    max_suit = max(suit_counts.values())
    is_monotone = max_suit == 3
    is_two_tone = max_suit == 2
    is_rainbow = max_suit == 1

    # Connectivity: gaps entre cartas únicas
    unique_vals = sorted(set(vals), reverse=True)
    if len(unique_vals) >= 2:
        gaps = [unique_vals[i] - unique_vals[i+1] for i in range(len(unique_vals)-1)]
        max_gap = max(gaps)
        sum_gaps = sum(gaps)
    else:
        max_gap = 0
        sum_gaps = 0

    # Connected: hay al menos dos cartas con gap <= 2 entre ellas
    is_connected = (len(unique_vals) >= 2 and min([unique_vals[i] - unique_vals[i+1] for i in range(len(unique_vals)-1)]) <= 2) if len(unique_vals) >= 2 else False

    # Straight draws probables: si las cartas están dentro de una ventana de 5 ranks
    if len(unique_vals) >= 2:
        spread = unique_vals[0] - unique_vals[-1]
        has_straight_draw = spread <= 4 and not is_paired
    else:
        has_straight_draw = False

    has_flush_draw = is_two_tone or is_monotone

    # Cantidad de cartas altas/bajas
    n_high_cards = sum(1 for v in vals if v >= RANK_VAL['T'])  # T+
    n_low_cards = sum(1 for v in vals if v <= RANK_VAL['6'])
    has_face_card = any(v >= RANK_VAL['J'] for v in vals)

    high_card = RANKS_REVERSE[vals[0]]

    # Categoría dominante
    if is_monotone:
        category = 'monotone'
    elif is_paired:
        category = 'paired'
    elif is_wet := (has_straight_draw and has_flush_draw and is_connected):
        category = 'wet'
    elif not has_flush_draw and not has_straight_draw and not is_connected:
        category = 'dry'
    elif n_low_cards == 3:
        category = 'low'
    elif has_flush_draw or has_straight_draw:
        category = 'semi-wet'
    else:
        category = 'dry'

    # is_dry / is_wet flags (overlap con category, pero más permisivos)
    is_dry = category in ('dry',) or (not has_flush_draw and not is_connected)
    is_wet = category in ('wet', 'semi-wet') or (has_flush_draw and has_straight_draw)

    return BoardTexture(
        high_card=high_card,
        is_paired=is_paired,
        is_trips=is_trips,
        is_monotone=is_monotone,
        is_two_tone=is_two_tone,
        is_rainbow=is_rainbow,
        is_connected=is_connected,
        has_straight_draw=has_straight_draw,
        has_flush_draw=has_flush_draw,
        is_dry=is_dry,
        is_wet=is_wet,
        has_face_card=has_face_card,
        n_high_cards=n_high_cards,
        n_low_cards=n_low_cards,
        category=category,
    )


RANKS_REVERSE = {v: r for r, v in RANK_VAL.items()}


# ============================================================
# RANGE / NUT ADVANTAGE
# Heurística: depende de las posiciones del agresor y caller
# ============================================================

@dataclass
class RangeAdvantage:
    raiser_has_range_adv: bool
    raiser_has_nut_adv: bool
    flop_favors: str  # 'raiser', 'caller', 'neutral'
    explanation: str


def assess_range_advantage(flop: List[Card], raiser_pos: str, caller_pos: str) -> RangeAdvantage:
    """
    Heurística simplificada de range/nut advantage.

    Lógica:
    - Boards con A/K alto generalmente favorecen al raiser (más Ax/Kx fuertes)
    - Boards medios (T-7 high, connected) favorecen al caller (más implied odds)
    - Boards bajos sin face card favorecen al caller (BB calling range tiene 65s, 76s, etc.)
    - Boards monotone son neutrales o favorecen al caller
    """
    if not flop or len(flop) != 3:
        return RangeAdvantage(False, False, 'neutral', '')

    tex = classify_flop(flop)
    if not tex:
        return RangeAdvantage(False, False, 'neutral', '')

    high_val = RANK_VAL[tex.high_card]
    raiser_adv = False
    nut_adv = False
    explanation = []

    # Posición del raiser influye en su rango
    raiser_is_early = raiser_pos in ('UTG', 'MP')  # rango más fuerte/tight
    raiser_is_late = raiser_pos in ('CO', 'BTN', 'SB')  # rango más ancho

    # Boards con A
    if tex.high_card == 'A':
        raiser_adv = True
        if raiser_is_late or raiser_is_early:
            nut_adv = True
            explanation.append('A-high: raiser tiene muchos Ax fuertes (AK, AQ, AJ, sets de A)')
        else:
            explanation.append('A-high: raiser tiene range advantage')

    # Boards con K (sin A)
    elif tex.high_card == 'K':
        raiser_adv = True
        nut_adv = raiser_is_early  # UTG/MP tienen KK, AK
        explanation.append('K-high: raiser favorecido, especialmente si abrió temprano')

    # Boards con Q
    elif tex.high_card == 'Q':
        if raiser_is_early:
            raiser_adv = True
            nut_adv = True
            explanation.append('Q-high y raiser abrió temprano: ventaja clara')
        else:
            raiser_adv = True
            explanation.append('Q-high: ligera ventaja del raiser')

    # Boards J o T high
    elif tex.high_card in ('J', 'T'):
        if tex.is_connected and tex.has_flush_draw:
            # Boards mojados medios favorecen al caller
            raiser_adv = False
            explanation.append(f'{tex.high_card}-high conectado: caller tiene muchos draws e implied odds')
        elif raiser_is_early:
            raiser_adv = True
            explanation.append(f'{tex.high_card}-high secco: raiser temprano sigue favorecido (overpairs)')
        else:
            explanation.append(f'{tex.high_card}-high: spot neutral')

    # Boards bajos (9-high y abajo)
    else:
        if tex.n_low_cards == 3:
            # 763, 642, etc. — favorece al caller del BB
            explanation.append('Board bajo: favorece al rango de BB calling (suited connectors, pares chicos)')
        else:
            explanation.append('Board medio-bajo: ligera ventaja para el caller')

    # Ajustes por textura
    if tex.is_monotone:
        explanation.append('monotone reduce nut advantage del raiser (caller puede tener flush)')
        nut_adv = False

    if tex.is_paired and tex.high_card in ('A', 'K', 'Q', 'J'):
        explanation.append('paired alto: raiser conserva range adv (overpairs y top pair)')
        raiser_adv = True

    if tex.is_paired and tex.n_low_cards >= 2:
        # 7-7-2, 8-8-3, etc.
        raiser_adv = False
        explanation.append('paired bajo: caller puede tener mucho trip set')

    favors = 'raiser' if raiser_adv else ('caller' if not raiser_adv and tex.n_low_cards == 3 else 'neutral')

    return RangeAdvantage(
        raiser_has_range_adv=raiser_adv,
        raiser_has_nut_adv=nut_adv,
        flop_favors=favors,
        explanation='. '.join(explanation)
    )


# ============================================================
# SCARE CARDS en turn/river
# ============================================================

def is_scare_card(prev_board: List[Card], new_card: Card, raiser_pos: str = None) -> bool:
    """
    ¿La nueva carta cambia significativamente la dinámica?
    Heurísticas:
    - Overcard a top pair existente
    - Completar flush draw
    - Completar straight draw obvio
    """
    if not prev_board:
        return False

    prev_max = max(c.value for c in prev_board)
    if new_card.value > prev_max:
        return True  # overcard

    # Flush completion
    suit_counts = {}
    for c in prev_board:
        suit_counts[c.suit] = suit_counts.get(c.suit, 0) + 1
    if suit_counts.get(new_card.suit, 0) == 2:
        return True  # ahora hay 3 del palo

    # Straight obvio: si la nueva carta crea una secuencia evidente
    all_vals = sorted([c.value for c in prev_board] + [new_card.value])
    for i in range(len(all_vals) - 2):
        if all_vals[i+2] - all_vals[i] <= 3:
            # 3 cartas dentro de 4 ranks — straight muy probable
            return True

    return False
