"""
Evaluador de manos de poker usando Treys (15.000+ evals/seg).

Mantiene la misma interfaz que el evaluator viejo (evaluate_7card devuelve int)
pero por debajo usa la librería treys para velocidad y correctitud.

NOTA: Treys usa el sistema invertido: 1 = Royal Flush (mejor), 7462 = peor.
Para mantener compat con el código viejo (más grande = mejor), invertimos:
  result = 7463 - treys_score

Categorías de hand class:
  1 = Straight Flush       → ahora ~7462
  2 = Four of a Kind
  3 = Full House
  4 = Flush
  5 = Straight
  6 = Three of a Kind
  7 = Two Pair
  8 = Pair
  9 = High Card            → ahora ~1
"""

from typing import List
from treys import Card as TreysCard, Evaluator
from core.models import Card


_evaluator = Evaluator()
_treys_cache = {}


def _to_treys(card: Card) -> int:
    """Convierte nuestro Card a int de Treys."""
    key = (card.rank, card.suit)
    if key in _treys_cache:
        return _treys_cache[key]
    treys_str = card.rank + card.suit.lower()
    treys_int = TreysCard.new(treys_str)
    _treys_cache[key] = treys_int
    return treys_int


def evaluate_7card(cards: List[Card]) -> int:
    """
    Evalúa la mejor mano de 5 entre cualquier número de cartas (5-7).
    Retorna int comparable: más grande = mejor mano.
    """
    if len(cards) < 5:
        return 0

    treys_cards = [_to_treys(c) for c in cards]
    hand = treys_cards[:2]
    board = treys_cards[2:]
    score = _evaluator.evaluate(board, hand)
    # Invertir: más grande = mejor. Nosotros queremos al revés.
    return 7463 - score


def hand_class_name(cards: List[Card]) -> str:
    """Devuelve el nombre legible de la mano: 'Pair', 'Two Pair', 'Flush', etc."""
    if len(cards) < 5:
        return 'Incomplete'

    treys_cards = [_to_treys(c) for c in cards]
    if len(treys_cards) < 5:
        return 'Incomplete'

    hand = treys_cards[:2]
    board = treys_cards[2:]

    score = _evaluator.evaluate(board, hand)
    class_int = _evaluator.get_rank_class(score)
    return _evaluator.class_to_string(class_int)


def hand_class_index(cards: List[Card]) -> int:
    """
    Devuelve un int representando categoría de mano para comparación rápida:
      8 = straight flush (mejor)
      7 = quads
      6 = full house
      5 = flush
      4 = straight
      3 = trips
      2 = two pair
      1 = pair
      0 = high card
    """
    if len(cards) < 5:
        return 0

    treys_cards = [_to_treys(c) for c in cards]
    hand = treys_cards[:2]
    board = treys_cards[2:]

    score = _evaluator.evaluate(board, hand)
    class_int = _evaluator.get_rank_class(score)
    # Treys: 1=SF, 2=quads, ..., 9=high card
    # Convertir a: 8=SF, 7=quads, ..., 0=high card
    return 9 - class_int
