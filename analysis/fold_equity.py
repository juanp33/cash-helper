"""Fold equity multiway y EV pedagógico de apuestas/faroles."""

from typing import Dict
from core.models import Hand
from analysis.lines import PostflopLine


def calculate_fold_equity(hand: Hand, line: PostflopLine, equity_when_called: float = None) -> Dict:
    if line.hero_action not in ('bets', 'raises') or line.bet_size <= 0 or line.pot_before <= 0:
        return {
            'fe_required_raw': None,
            'fe_required': None,
            'fe_realized': None,
            'fe_ev_if_called': None,
            'fe_ev_realized': None,
            'fe_multiway_players': 0,
            'fe_model': 'none',
        }

    pot = line.pot_before
    risk = line.bet_size
    equity = max(0.0, min(1.0, equity_when_called if equity_when_called is not None else 0.0))

    raw_required = risk / (risk + pot) * 100
    # On a bet the caller matches the full risk. On a raise, part of Hero's
    # risk is the call already faced, so villain only calls the extra raise.
    caller_delta = risk if line.hero_action == 'bets' else max(0.0, risk - (line.facing_size or 0.0))
    called_pot = pot + risk + caller_delta
    ev_if_called = equity * called_pot - risk
    if ev_if_called >= 0:
        required_with_equity = 0.0
    else:
        denom = pot - ev_if_called
        required_with_equity = (-ev_if_called / denom * 100) if denom > 0 else 100.0

    outcome = _multiway_outcome(hand, line)
    realized = outcome['fe_realized']
    if realized is True:
        ev_realized = pot
    elif realized is False:
        ev_realized = ev_if_called
    else:
        ev_realized = None

    return {
        'fe_required_raw': round(raw_required, 1),
        'fe_required': round(max(0.0, min(100.0, required_with_equity)), 1),
        'fe_realized': realized,
        'fe_ev_if_called': round(ev_if_called, 3),
        'fe_ev_realized': None if ev_realized is None else round(ev_realized, 3),
        'fe_multiway_players': outcome['responders'],
        'fe_model': 'multiway_equity' if equity_when_called is not None else 'multiway_zero_equity',
        'fe_callers': outcome['callers'],
        'fe_folders': outcome['folders'],
    }


def _multiway_outcome(hand: Hand, line: PostflopLine) -> Dict:
    actions_after = hand.actions_by_street(line.street)[line.action_index + 1:]
    callers = 0
    folders = 0
    responders = set()

    for action in actions_after:
        # Si Hero vuelve a actuar, esta secuencia de FE ya quedó cerrada.
        if action.player == hand.hero:
            break
        if action.action in ('folds', 'calls', 'raises'):
            responders.add(action.player)
        if action.action == 'folds':
            folders += 1
        elif action.action in ('calls', 'raises'):
            callers += 1
            # El primer call/raise rival ya invalida FE realizada para este intento.
            return {
                'fe_realized': False,
                'responders': len(responders),
                'callers': callers,
                'folders': folders,
            }

    if folders > 0:
        realized = True
    else:
        realized = None

    return {
        'fe_realized': realized,
        'responders': len(responders),
        'callers': callers,
        'folders': folders,
    }
