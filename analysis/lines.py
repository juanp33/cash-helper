"""
Detector de líneas postflop específicas.

Identifica patterns como:
- cbet: agresor preflop apuesta primera calle postflop
- donk: caller preflop apuesta antes que el agresor
- check_raise: check seguido de raise sobre la bet del otro
- probe: bet OOP en turn/river después que IP checkeó flop
- delayed_cbet: agresor preflop checkea flop y betea turn
- float: caller IP que paga flop con plan de robar turn
- stab: alguien apuesta cuando el agresor preflop checkea
- second_barrel: cbet seguido de bet en turn
- third_barrel: cbet + barrel + bet en river
- give_up: cbet sin barrel
- check_back: agresor IP checkea cuando ofreció apostar
"""

from dataclasses import dataclass, field
from typing import List, Dict, Optional
from core.models import Hand, Action, Card


@dataclass
class PostflopLine:
    """Representa una decisión específica de Hero con su contexto."""
    street: str               # flop/turn/river
    action_index: int         # índice de la acción dentro de la calle
    line_type: str            # 'cbet', 'donk', 'check_raise', 'probe', etc.
    hero_action: str          # 'bets', 'raises', 'calls', 'folds', 'checks'
    bet_size: float           # tamaño de la apuesta de Hero (si aplica)
    pot_before: float
    size_pct: Optional[float] # bet como % del pot
    hero_role: str            # 'aggressor', 'caller', 'first_to_act_postflop'
    in_position: bool
    facing: str               # 'first_to_act', 'facing_bet', 'facing_raise', 'facing_check'
    facing_size: float        # tamaño que enfrenta (si aplica)


def detect_hero_lines(hand: Hand) -> List[PostflopLine]:
    """
    Detecta TODAS las decisiones postflop de Hero con su línea específica.
    """
    if not hand.hero:
        return []

    lines = []
    pf_agg = hand.preflop_aggressor()
    hero_was_aggressor = (pf_agg == hand.hero)

    # Tracking de qué pasó en cada calle
    cbet_happened = False  # ¿se cbeteó en flop?
    flop_was_checked = False  # ¿se checkeó el flop completo?
    flop_cbet_caller = None  # quién pagó el cbet del flop
    last_aggressor = pf_agg  # quién es el agresor actual

    for street in ['flop', 'turn', 'river']:
        if not hand.hero_saw_street(street):
            break

        actions = hand.actions_by_street(street)
        if not actions:
            continue

        # Trackeo de qué pasa antes de cada acción de Hero
        bet_facing = 0  # bet pendiente
        n_checks_before_hero = 0
        n_bets_before_hero = 0
        n_raises_before_hero = 0
        someone_bet = False
        last_bettor = None

        for idx, act in enumerate(actions):
            if act.player == hand.hero:
                # Construir la línea
                line = _classify_line(
                    hand, act, street, idx,
                    hero_was_aggressor=hero_was_aggressor,
                    bet_facing=bet_facing,
                    someone_bet=someone_bet,
                    last_bettor=last_bettor,
                    cbet_happened_flop=cbet_happened,
                    flop_was_checked=flop_was_checked,
                    last_aggressor=last_aggressor,
                    n_actions_before=idx,
                )
                lines.append(line)

            # Actualizar estado para próximas acciones
            if act.action == 'bets':
                bet_facing = act.amount
                someone_bet = True
                last_bettor = act.player
                if street == 'flop' and act.player == pf_agg:
                    cbet_happened = True
            elif act.action == 'raises':
                bet_facing = act.total
                someone_bet = True
                last_bettor = act.player
                last_aggressor = act.player
            elif act.action == 'calls':
                if street == 'flop' and last_bettor == pf_agg:
                    flop_cbet_caller = act.player
            elif act.action == 'checks':
                pass  # mantiene bet_facing

        # ¿Se checkeó toda la calle? (para detectar delayed cbet / probe en próximas calles)
        if street == 'flop':
            flop_was_checked = all(a.action in ('checks',) for a in actions)

    return lines


def _initial_street_invested(hand: Hand, street: str) -> Dict[str, float]:
    """Dinero ya puesto antes de las acciones guardadas de la calle."""
    if street != 'preflop':
        return {}

    invested = {}
    for seat in hand.seats:
        if seat.position == 'SB':
            invested[seat.player] = hand.sb
        elif seat.position == 'BB':
            invested[seat.player] = hand.bb
        elif seat.position == 'BTN' and len(hand.seats) == 2:
            invested[seat.player] = hand.sb
    return invested


def _action_contribution(action: Action, street_invested: Dict[str, float]) -> float:
    """Importe real que la acción agrega al pozo en esta calle."""
    if action.action in ('calls', 'bets'):
        amount = action.amount
    elif action.action == 'raises':
        previous = street_invested.get(action.player, 0.0)
        amount = action.total - previous
        if amount <= 0:
            amount = action.amount
    else:
        amount = 0.0

    if amount:
        street_invested[action.player] = street_invested.get(action.player, 0.0) + amount
    return amount


def _player_invested_before_action(hand: Hand, street: str, idx: int, player: str) -> float:
    invested = _initial_street_invested(hand, street)
    for i, action in enumerate(hand.actions_by_street(street)):
        if i >= idx:
            break
        _action_contribution(action, invested)
    return invested.get(player, 0.0)


def _amount_to_call(hand: Hand, street: str, idx: int, player: str) -> float:
    invested = _initial_street_invested(hand, street)
    for i, action in enumerate(hand.actions_by_street(street)):
        if i >= idx:
            break
        _action_contribution(action, invested)
    max_invested = max(invested.values()) if invested else 0.0
    return max(0.0, max_invested - invested.get(player, 0.0))


def _classify_line(
    hand: Hand, action: Action, street: str, idx: int,
    hero_was_aggressor: bool, bet_facing: float, someone_bet: bool,
    last_bettor: Optional[str], cbet_happened_flop: bool,
    flop_was_checked: bool, last_aggressor: Optional[str],
    n_actions_before: int,
) -> PostflopLine:
    """Clasifica la línea de una acción de Hero."""

    pot_before = _pot_at_action(hand, street, idx)
    in_position = _hero_in_position_for_street(hand, street)

    # Default
    line_type = 'unknown'
    hero_role = 'caller' if not hero_was_aggressor else 'aggressor'

    # Sizing
    bet_size = 0.0
    if action.action == 'bets':
        bet_size = action.amount
    elif action.action == 'raises':
        already_put = _player_invested_before_action(hand, street, idx, action.player)
        bet_size = action.total - already_put
        if bet_size <= 0:
            bet_size = action.amount

    size_pct = (bet_size / pot_before * 100) if (pot_before > 0 and bet_size > 0) else None

    # Facing
    facing_size = _amount_to_call(hand, street, idx, hand.hero) if hand.hero else bet_facing

    if action.action == 'folds' or action.action == 'calls':
        facing = 'facing_bet' if facing_size > 0 else 'facing_check'
    elif bet_facing > 0:
        facing = 'facing_bet' if action.action == 'bets' else 'facing_raise'
    else:
        facing = 'first_to_act'

    # ============ CLASIFICACIÓN DE LÍNEA ============

    if action.action == 'bets':
        if street == 'flop' and hero_was_aggressor and not someone_bet:
            line_type = 'cbet'
        elif street == 'flop' and not hero_was_aggressor and not someone_bet:
            line_type = 'donk'
        elif street == 'turn':
            if hero_was_aggressor and cbet_happened_flop:
                line_type = 'second_barrel'
            elif hero_was_aggressor and flop_was_checked:
                line_type = 'delayed_cbet'
            elif not hero_was_aggressor and flop_was_checked:
                line_type = 'probe'  # caller toma el lead después de check flop
            elif not hero_was_aggressor:
                line_type = 'donk_turn'
            else:
                line_type = 'bet_turn'
        elif street == 'river':
            if hero_was_aggressor:
                line_type = 'third_barrel'
            else:
                line_type = 'probe_river'

    elif action.action == 'raises':
        # Bet preexistente, Hero raisea
        if street == 'flop' and bet_facing > 0:
            if last_bettor and last_bettor != hand.hero:
                line_type = 'check_raise' if _hero_checked_first(hand, street) else 'raise'
        elif street in ('turn', 'river'):
            line_type = f'raise_{street}'
        else:
            line_type = 'raise'

    elif action.action == 'calls':
        if bet_facing > 0:
            if street == 'flop' and last_bettor == hand.preflop_aggressor():
                line_type = 'call_cbet'
            elif street == 'turn':
                line_type = 'call_turn'
            elif street == 'river':
                line_type = 'call_river'
            else:
                line_type = 'call_bet'

    elif action.action == 'checks':
        if street == 'flop' and hero_was_aggressor:
            line_type = 'check_back_cbet' if in_position else 'gave_up_cbet'
        elif street == 'turn' and hero_was_aggressor and cbet_happened_flop:
            line_type = 'check_back_turn'
        elif not someone_bet:
            line_type = 'check'
        else:
            line_type = 'check'

    elif action.action == 'folds':
        if street == 'flop':
            line_type = 'fold_to_cbet' if last_bettor == hand.preflop_aggressor() else 'fold_to_bet'
        else:
            line_type = f'fold_{street}'

    return PostflopLine(
        street=street,
        action_index=idx,
        line_type=line_type,
        hero_action=action.action,
        bet_size=bet_size,
        pot_before=pot_before,
        size_pct=size_pct,
        hero_role=hero_role,
        in_position=in_position,
        facing=facing,
        facing_size=facing_size,
    )


def _pot_at_action(hand: Hand, street: str, idx: int) -> float:
    """Pot antes de la acción idx en la calle."""
    pot = hand.sb + hand.bb
    streets_order = ['preflop', 'flop', 'turn', 'river']
    target_idx = streets_order.index(street)

    # Sumar todas las invests de calles anteriores
    for prev_street in streets_order[:target_idx]:
        street_invested = _initial_street_invested(hand, prev_street)
        for a in hand.actions_by_street(prev_street):
            pot += _action_contribution(a, street_invested)

    # Sumar las acciones de esta calle hasta idx
    street_invested = _initial_street_invested(hand, street)
    for i, a in enumerate(hand.actions_by_street(street)):
        if i >= idx:
            break
        pot += _action_contribution(a, street_invested)

    return pot


def _hero_in_position_for_street(hand: Hand, street: str) -> bool:
    actions = hand.actions_by_street(street)
    if not actions or not hand.hero:
        return False
    last = actions[-1].player
    return last == hand.hero


def _hero_checked_first(hand: Hand, street: str) -> bool:
    """¿Hero checkeó al menos una vez en esta calle antes del raise?"""
    for a in hand.actions_by_street(street):
        if a.player == hand.hero and a.action == 'checks':
            return True
        if a.player == hand.hero and a.action != 'checks':
            return False
    return False


# Helper: label legible
LINE_LABELS = {
    'cbet': 'CBet flop',
    'donk': 'Donk bet flop',
    'check_raise': 'Check-raise',
    'probe': 'Probe bet turn',
    'probe_river': 'Probe bet river',
    'delayed_cbet': 'Delayed cbet',
    'second_barrel': '2nd barrel turn',
    'third_barrel': '3rd barrel river',
    'check_back_cbet': 'Check back flop (IP)',
    'gave_up_cbet': 'Gave up cbet (OOP)',
    'check_back_turn': 'Check back turn',
    'fold_to_cbet': 'Fold vs cbet',
    'call_cbet': 'Call cbet',
    'fold_to_bet': 'Fold vs bet',
    'fold_turn': 'Fold vs turn bet',
    'fold_river': 'Fold vs river bet',
    'call_turn': 'Call turn bet',
    'call_river': 'Call river bet',
    'donk_turn': 'Donk bet turn',
    'bet_turn': 'Bet turn',
    'check': 'Check',
    'raise': 'Raise',
    'unknown': '?',
}


def line_label(line_type: str) -> str:
    return LINE_LABELS.get(line_type, line_type)
