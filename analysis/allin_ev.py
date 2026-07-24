"""
Cálculo de EV de all-ins (similar a PokerTracker / Hold'em Manager).

Concepto: cuando dos+ jugadores van all-in antes del river, el resultado real
(ganar o perder el pot) tiene mucha varianza. El EV adjusted te muestra cuánto
DEBERÍAS haber ganado en promedio según la equity en ese punto.

EV ajustado = (pot_total × equity_hero) − cantidad_hero_invertida

Diferencia entre EV adj y resultado real = "variance" (running good/bad).

Limitaciones honestas:
- Solo se calcula si conocemos las cartas de hero Y villain (showdown)
- Multi-way all-ins simplificados a HU
- Side-pots no se modelan (asume main pot único)
"""

from typing import List, Optional, Tuple, Dict
from core.models import Hand, Card, Action
from core.equity import equity_vs_hand


def calculate_allin_ev(hand: Hand) -> Optional[Dict]:
    """
    Si la mano tuvo all-in con showdown antes del river, calcula EV adjustment.

    Returns dict con:
      - had_allin: True/False
      - street: street donde fue el all-in
      - board_at_allin: board en ese momento
      - hero_equity: equity de hero al momento del all-in
      - pot_at_showdown: pot total
      - hero_invested: cuánto puso hero en total
      - actual_result: lo que realmente ganó/perdió (= hero_net)
      - ev_result: lo que debería haber ganado por equity
      - ev_adjustment: ev_result − actual_result (positivo = corrió mal, neg = corrió bien)

    O None si no aplica.
    """
    if not hand.hero_cards:
        return None

    # 1. Detectar si hubo all-in con showdown
    allin_street = _detect_allin_street(hand)
    if not allin_street:
        return None

    # 2. Necesitamos las cartas del villain (debe haber showdown)
    villain_cards = _get_villain_cards_at_showdown(hand)
    if not villain_cards:
        return None

    # 3. Board al momento del all-in
    board = _board_at_street(hand, allin_street)
    if board is None:
        return None

    # 4. Si el all-in fue EN el river, ya no hay equity (es 100% o 0%), no aporta info
    if allin_street == 'river':
        return None

    # 5. Calcular equity
    try:
        hero_win, villain_win, tie = equity_vs_hand(
            hand.hero_cards,
            villain_cards,
            board
        )
        # Hero equity total = wins + half of ties
        hero_equity = hero_win + tie * 0.5
    except Exception:
        return None

    # 6. Calcular pot final y cuánto puso hero
    pot_total = hand.pot
    hero_invested = hand.hero_invested

    # 7. EV ajustado
    # EV = (pot × equity) − inversión propia
    # Resultado real = hero_net (puede ser positivo o negativo)
    # ev_result es lo que "debería haber ganado/perdido" en promedio
    ev_result = (pot_total * hero_equity) - hero_invested
    actual_result = hand.hero_net

    # Diferencia: positivo si corrió mal (le tocó menos que su EV)
    # negativo si corrió bien (le tocó más que su EV)
    ev_adjustment = ev_result - actual_result

    return {
        'had_allin': True,
        'street': allin_street,
        'board_at_allin': board,
        'hero_equity': hero_equity,
        'pot_at_showdown': pot_total,
        'hero_invested': hero_invested,
        'actual_result': actual_result,
        'ev_result': ev_result,
        'ev_adjustment': ev_adjustment,
    }


def _detect_allin_street(hand: Hand) -> Optional[str]:
    """
    Detecta en qué calle se produjo el primer all-in que llegó a showdown
    donde HERO participó.
    Returns 'preflop', 'flop', 'turn', 'river', o None.
    """
    streets = [
        ('preflop', hand.preflop_actions),
        ('flop', hand.flop_actions),
        ('turn', hand.turn_actions),
        ('river', hand.river_actions),
    ]

    # Buscar primer all-in donde hero esté involucrado (puso o call o raise allin)
    for street_name, actions in streets:
        # Verificar si hero apostó/raiseó/calleó en esta calle
        hero_in_street = any(
            (a.player == hand.hero and a.allin)
            or (a.player == hand.hero and a.action in ('calls', 'raises') and any(prev.allin for prev in actions[:i]))
            or (a.allin and a.action == 'calls' and a.player != hand.hero and _previous_aggressor(actions[:i]) == hand.hero)
            for i, a in enumerate(actions)
        )
        # Verificar si hubo all-in en esta calle
        any_allin = any(a.allin for a in actions)

        if any_allin and hero_in_street:
            # Verificar que la mano haya llegado a showdown
            if _hand_reached_showdown(hand):
                return street_name

    # Fallback para históricos parseados sin soporte de straddle all-in.
    if _detect_preflop_straddle_allin_fallback(hand):
        return 'preflop'

    return None


def _detect_preflop_straddle_allin_fallback(hand: Hand) -> bool:
    if not hand.raw_text or not _hand_reached_showdown(hand):
        return False
    txt = hand.raw_text.lower()
    if 'straddle' not in txt or 'and is all-in' not in txt:
        return False
    # Hero debe haber continuado preflop frente al all-in.
    return any(a.player == hand.hero and a.action in ('calls', 'raises') for a in hand.preflop_actions)


def _previous_aggressor(actions: List[Action]) -> Optional[str]:
    last = None
    for action in actions:
        if action.action in ('bets', 'raises'):
            last = action.player
    return last


def _hand_reached_showdown(hand: Hand) -> bool:
    """True si la mano llegó a showdown (hero + al menos 1 villain mostraron cartas)."""
    if not hand.shows:
        return False
    # Hero debe tener cartas
    if hand.hero not in hand.shows and not hand.hero_cards:
        return False
    # Al menos 1 villain mostró
    villains_showed = [p for p in hand.shows if p != hand.hero]
    return len(villains_showed) > 0


def _get_villain_cards_at_showdown(hand: Hand) -> Optional[List[Card]]:
    """Cartas del primer villain que mostró en showdown."""
    if not hand.shows:
        return None
    for player, cards in hand.shows.items():
        if player != hand.hero and cards:
            return cards
    return None


def _board_at_street(hand: Hand, street: str) -> Optional[List[Card]]:
    """Cartas del board al momento del all-in (para calcular equity correctamente)."""
    if street == 'preflop':
        return []  # Sin cartas todavía
    elif street == 'flop':
        return hand.flop if hand.flop else None
    elif street == 'turn':
        if hand.flop and hand.turn:
            return hand.flop + [hand.turn]
        return None
    elif street == 'river':
        if hand.flop and hand.turn and hand.river:
            return hand.flop + [hand.turn, hand.river]
        return None
    return None
