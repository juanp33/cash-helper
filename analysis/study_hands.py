"""
Detección automática de manos importantes para estudiar en el solver.

5 criterios independientes:
1. Pérdidas grandes (Hero perdió >$threshold)
2. Líneas multi-barrel (Hero hizo 3+ apuestas postflop)
3. Major leaks detectados por el analyzer
4. Decisiones borderline (equity 35-55%, zona gris GTO)
5. Pots multiway al river
"""

from typing import List, Dict
from db import sqlite_store


def big_losses(threshold: float = 0.50, limit: int = 30) -> List[Dict]:
    """Manos donde Hero perdió más de threshold dólares."""
    return sqlite_store.query("""
        SELECT hand_id, datetime, hero_cards, hero_hand_label,
               hero_position, hero_net, pot,
               flop, turn, river
        FROM hands
        WHERE hero_net <= -?
          AND flop IS NOT NULL AND flop != ''
        ORDER BY hero_net ASC
        LIMIT ?
    """, (threshold, limit))


def multi_barrel_hands(limit: int = 30) -> List[Dict]:
    """Manos donde Hero hizo bet o raise 3+ veces postflop."""
    # Buscar hand_ids donde Hero tiene 3+ acciones agresivas en postflop_decisions
    rows = sqlite_store.query("""
        SELECT h.hand_id, h.datetime, h.hero_cards, h.hero_hand_label,
               h.hero_position, h.hero_net, h.pot,
               h.flop, h.turn, h.river,
               COUNT(d.id) as aggressive_actions
        FROM hands h
        JOIN postflop_decisions d ON h.hand_id = d.hand_id
        WHERE d.actual_action IN ('bets', 'raises')
          AND h.flop IS NOT NULL AND h.flop != ''
        GROUP BY h.hand_id
        HAVING aggressive_actions >= 3
        ORDER BY ABS(h.hero_net) DESC
        LIMIT ?
    """, (limit,))
    return rows


def major_leaks(limit: int = 30) -> List[Dict]:
    """Manos donde el analyzer marcó al menos una decisión como 'major'."""
    return sqlite_store.query("""
        SELECT DISTINCT h.hand_id, h.datetime, h.hero_cards, h.hero_hand_label,
               h.hero_position, h.hero_net, h.pot,
               h.flop, h.turn, h.river,
               (SELECT COUNT(*) FROM postflop_decisions
                WHERE hand_id = h.hand_id AND severity = 'major') as major_count
        FROM hands h
        JOIN postflop_decisions d ON h.hand_id = d.hand_id
        WHERE d.severity = 'major'
        ORDER BY major_count DESC, ABS(h.hero_net) DESC
        LIMIT ?
    """, (limit,))


def borderline_decisions(limit: int = 30) -> List[Dict]:
    """Manos con decisiones donde equity estuvo en zona gris (35-55%)."""
    return sqlite_store.query("""
        SELECT DISTINCT h.hand_id, h.datetime, h.hero_cards, h.hero_hand_label,
               h.hero_position, h.hero_net, h.pot,
               h.flop, h.turn, h.river,
               (SELECT AVG(equity) FROM postflop_decisions
                WHERE hand_id = h.hand_id AND equity BETWEEN 0.35 AND 0.55) as avg_borderline_eq
        FROM hands h
        JOIN postflop_decisions d ON h.hand_id = d.hand_id
        WHERE d.equity BETWEEN 0.35 AND 0.55
          AND h.flop IS NOT NULL AND h.flop != ''
        ORDER BY ABS(h.hero_net) DESC
        LIMIT ?
    """, (limit,))


def multiway_rivers(limit: int = 30) -> List[Dict]:
    """Pots multiway que llegaron al river. Spots complejos donde solver ayuda mucho."""
    # Aproximamos multiway contando jugadores que vieron flop
    # Un proxy: pot grande relativo a las ciegas (>= 8bb pot al flop) suele indicar multiway
    return sqlite_store.query("""
        SELECT h.hand_id, h.datetime, h.hero_cards, h.hero_hand_label,
               h.hero_position, h.hero_net, h.pot,
               h.flop, h.turn, h.river
        FROM hands h
        WHERE h.river IS NOT NULL AND h.river != ''
          AND h.flop IS NOT NULL AND h.flop != ''
          AND h.pot >= 0.30
          AND EXISTS (
            SELECT 1 FROM postflop_decisions d
            WHERE d.hand_id = h.hand_id AND d.street = 'flop'
          )
        ORDER BY h.pot DESC
        LIMIT ?
    """, (limit,))


def all_study_categories() -> Dict[str, List[Dict]]:
    """Devuelve los 5 listados para mostrar en la página /study."""
    return {
        'big_losses': big_losses(),
        'multi_barrel': multi_barrel_hands(),
        'major_leaks': major_leaks(),
        'borderline': borderline_decisions(),
        'multiway_rivers': multiway_rivers(),
    }
