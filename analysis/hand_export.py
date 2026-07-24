"""
Export de una mano completa a TXT legible.

Incluye:
- Info general
- Asientos y posiciones (sin códigos feos)
- Acciones por calle con posiciones
- Análisis preflop GTO
- Análisis postflop por línea con equity
"""

from typing import Optional
from db import sqlite_store
from analysis.lines import line_label


def export_hand_full(hand_id: str) -> Optional[str]:
    """Genera el texto completo de una mano."""
    hand = sqlite_store.load_hand(hand_id)
    if not hand:
        return None

    preflop_dec = sqlite_store.query(
        "SELECT * FROM preflop_decisions WHERE hand_id = ?", (hand_id,)
    )
    postflop_dec = sqlite_store.query(
        """SELECT * FROM postflop_decisions WHERE hand_id = ?
           ORDER BY CASE street WHEN 'flop' THEN 1 WHEN 'turn' THEN 2 WHEN 'river' THEN 3 END,
                    action_index""",
        (hand_id,)
    )

    lines = []
    sep = '=' * 60

    # === HEADER ===
    lines.append(sep)
    lines.append(f"MANO #{hand.hand_id}")
    lines.append(sep)
    lines.append('')

    # === INFO GENERAL ===
    lines.append('INFORMACIÓN GENERAL')
    lines.append('-' * 40)
    if hand.datetime:
        lines.append(f"Fecha:          {hand.datetime}")
    lines.append(f"Mesa:           {hand.table} ({hand.max_players}-max)")
    lines.append(f"Stakes:         ${hand.sb}/${hand.bb}")
    lines.append(f"Tu posición:    {hand.position_of(hand.hero)}")
    if hand.hero_cards:
        cards_str = ' '.join(str(c) for c in hand.hero_cards)
        lines.append(f"Tus cartas:     {cards_str}  ({hand.hero_hand_label()})")
    lines.append(f"Net Hero:       ${hand.hero_net:+.2f}")
    lines.append(f"Pot final:      ${hand.pot:.2f}  (rake ${hand.rake:.2f})")
    lines.append('')

    # === ASIENTOS Y POSICIONES ===
    lines.append('ASIENTOS Y POSICIONES')
    lines.append('-' * 40)
    for s in hand.seats:
        role = 'HERO' if s.player == hand.hero else 'Villain'
        lines.append(f"Seat {s.seat}:  {role:7s}  pos: {s.position:4s}  stack: ${s.stack:.2f}")
    lines.append('')

    # === BOARD ===
    if hand.flop:
        lines.append('BOARD')
        lines.append('-' * 40)
        flop_str = ' '.join(str(c) for c in hand.flop)
        line = f"Flop:    {flop_str}"
        if hand.turn:
            line += f"   Turn: {hand.turn}"
        if hand.river:
            line += f"   River: {hand.river}"
        lines.append(line)
        lines.append('')

    # === ANÁLISIS PREFLOP GTO ===
    if preflop_dec:
        pd = preflop_dec[0]
        lines.append('ANÁLISIS PREFLOP GTO')
        lines.append('-' * 40)
        situation_labels = {
            'rfi': 'Open (RFI)',
            'facing_open': 'vs Open',
            'facing_3bet': 'vs 3-bet',
            'facing_4bet': 'vs 4-bet',
            'squeeze': 'Squeeze',
        }
        lines.append(f"Situación:      {situation_labels.get(pd['situation_type'], pd['situation_type'])}")
        lines.append(f"Tu acción:      {pd['actual_action']}")
        lines.append(f"Recomendada:    {pd['recommended_action']}" + (f"  ({pd['recommended_label']})" if pd['recommended_label'] else ''))
        lines.append(f"Resultado:      {'✓ Correcto' if pd['matches_gto'] else '✗ Fuera de GTO'}")
        if pd['explanation']:
            lines.append('')
            lines.append(f"Explicación:    {pd['explanation']}")
        lines.append('')

    # === ACCIONES POR CALLE ===
    lines.append('ACCIONES')
    lines.append('-' * 40)

    streets_info = [
        ('PREFLOP', hand.preflop_actions, None),
        ('FLOP', hand.flop_actions, ' '.join(str(c) for c in hand.flop) if hand.flop else None),
        ('TURN', hand.turn_actions, str(hand.turn) if hand.turn else None),
        ('RIVER', hand.river_actions, str(hand.river) if hand.river else None),
    ]

    for street_name, actions, street_cards in streets_info:
        if not actions:
            continue
        header = f"--- {street_name}"
        if street_cards:
            header += f" [{street_cards}]"
        header += ' ---'
        lines.append('')
        lines.append(header)
        for a in actions:
            pos = hand.position_of(a.player)
            who = 'HERO' if a.player == hand.hero else (pos or 'Villain')
            action_str = f"  {who:7s}  {a.action}"
            if a.amount > 0 or (a.action == 'raises' and a.total > 0):
                amount = a.total if a.action == 'raises' else a.amount
                action_str += f"  ${amount:.2f}"
            if a.allin:
                action_str += "  [ALL-IN]"
            lines.append(action_str)

    lines.append('')

    # === ANÁLISIS POSTFLOP ===
    if postflop_dec:
        lines.append('ANÁLISIS POSTFLOP POR LÍNEA')
        lines.append('-' * 40)
        for d in postflop_dec:
            lines.append('')
            severity_marker = {'major': '✗', 'minor': '!', 'ok': '✓'}.get(d['severity'], '·')
            header = f"[{severity_marker}] {d['street'].upper()} · {line_label(d['line_type'])} · {d['actual_action']}"
            if d.get('bet_size') and d['bet_size'] > 0:
                header += f"  ${d['bet_size']:.2f}"
                if d.get('size_pct'):
                    header += f"  ({d['size_pct']:.0f}% pot)"
            lines.append(header)

            details = []
            if d.get('hand_tier'):
                details.append(f"tier: {d['hand_tier']}")
            if d.get('board_category'):
                details.append(f"board: {d['board_category']}")
            if d.get('equity') is not None:
                details.append(f"equity: {d['equity']*100:.0f}%")
            details.append('IP' if d.get('hero_in_position') else 'OOP')
            details.append(d.get('hero_role', '?'))
            lines.append('     ' + ' · '.join(details))

            if d.get('concept_evaluation'):
                lines.append(f"     → {d['concept_evaluation']}")
            if d.get('suggestion'):
                lines.append(f"     💡 {d['suggestion']}")
        lines.append('')

    # === FOOTER ===
    lines.append(sep)
    lines.append(f"Generado por GG Poker Analyzer v2")
    lines.append(sep)

    return '\n'.join(lines)
