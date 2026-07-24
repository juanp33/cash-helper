"""
Análisis preflop con clasificación VALUE/BLUFF/MIXED.

Identifica la situación preflop de Hero (RFI, facing_open, facing_3bet, facing_4bet, squeeze)
y compara su acción con el rango GTO etiquetado.
"""

from typing import Optional, Dict
from core.models import Hand
from core.advisor import advise


def classify_preflop_situation(hand: Hand) -> Dict:
    """
    Determina la situación preflop del Hero.

    Tipos posibles:
    - rfi: hero abre primero
    - facing_open: alguien abrió antes
    - facing_3bet: hero abrió, alguien 3-beteó antes que hero actuara de nuevo
    - facing_4bet: hero hizo 3-bet, alguien 4-beteó
    - squeeze: hubo open + caller(s), hero puede 3-betear
    - walk_bb: nadie hizo nada y hero está en BB
    - limped_pot: hubo callers sin raise
    """
    hero = hand.hero
    if not hero:
        return {'type': 'unknown'}

    hero_pos = hand.position_of(hero)
    if not hero_pos:
        return {'type': 'unknown'}

    hero_hand = hand.hero_hand_label()
    if not hero_hand:
        return {'type': 'unknown'}

    actions = hand.preflop_actions

    # Trackeamos el flujo de la mano
    raises_seen = []  # lista de (player, action) raises hasta ahora
    callers = []
    hero_acted = False
    hero_first_action = None
    hero_first_idx = None

    for i, act in enumerate(actions):
        if act.player == hero and not hero_acted:
            hero_acted = True
            hero_first_action = act
            hero_first_idx = i
            # Detectamos situación basados en lo que pasó antes
            break

        if act.action == 'raises':
            raises_seen.append(act.player)
        elif act.action == 'calls':
            callers.append(act.player)

    if not hero_acted:
        return {'type': 'no_action', 'hero_pos': hero_pos, 'hero_hand': hero_hand}

    n_raises = len(raises_seen)
    n_callers = len(callers)

    base = {
        'hero_pos': hero_pos,
        'hero_hand': hero_hand,
        'hero_first_action': hero_first_action.action,
        'raises_before': n_raises,
        'callers_before': n_callers,
    }

    # ====== CLASIFICACIÓN ======

    # Nadie hizo nada → RFI (o walk BB)
    if n_raises == 0 and n_callers == 0:
        if hero_pos == 'BB':
            return {**base, 'type': 'walk_bb'}
        return {**base, 'type': 'rfi'}

    # Hubo callers sin raise (limp pot)
    if n_raises == 0 and n_callers > 0:
        return {**base, 'type': 'limped_pot'}

    # 1 raise, sin callers → facing_open
    if n_raises == 1 and n_callers == 0:
        opener = raises_seen[0]
        return {
            **base,
            'type': 'facing_open',
            'opener_pos': hand.position_of(opener),
        }

    # 1 raise + caller(s) → squeeze spot para hero
    if n_raises == 1 and n_callers >= 1:
        opener = raises_seen[0]
        return {
            **base,
            'type': 'squeeze',
            'opener_pos': hand.position_of(opener),
            'n_callers': n_callers,
        }

    # 2 raises → facing_3bet (si hero raiseó antes) o facing_3bet cold
    if n_raises == 2:
        # Hero raiseó antes? Buscamos en las acciones anteriores
        hero_raised_before = False
        for prior_act in actions[:hero_first_idx]:
            if prior_act.player == hero and prior_act.action == 'raises':
                hero_raised_before = True
                break

        if hero_raised_before:
            # Hero abrió, alguien 3-beteó
            opener_was_hero = True
            threebetter = raises_seen[1]  # el que 3-beteó
            return {
                **base,
                'type': 'facing_3bet',
                'threebetter_pos': hand.position_of(threebetter),
            }
        else:
            # Hero no raiseó, hay 2 raises (cold 4bet spot)
            return {
                **base,
                'type': 'facing_3bet_cold',
                'opener_pos': hand.position_of(raises_seen[0]),
                'threebetter_pos': hand.position_of(raises_seen[1]),
            }

    # 3+ raises → facing_4bet (si hero 3-beteó)
    if n_raises >= 3:
        # Buscamos si hero 3-beteó antes
        hero_3bet = False
        hero_raise_count = 0
        for prior_act in actions[:hero_first_idx]:
            if prior_act.player == hero and prior_act.action == 'raises':
                hero_raise_count += 1
        if hero_raise_count >= 1:
            # El último raiser es el 4-better
            fourbetter = raises_seen[-1]
            return {
                **base,
                'type': 'facing_4bet',
                'fourbetter_pos': hand.position_of(fourbetter),
            }
        return {**base, 'type': 'multi_raise_other'}

    return {**base, 'type': 'other'}


def gto_recommendation(situation: Dict) -> Optional[Dict]:
    """
    Devuelve la recomendación completa del advisor (con etiqueta value/bluff/mixed).
    """
    t = situation.get('type')
    pos = situation.get('hero_pos')
    h = situation.get('hero_hand')
    if not h or not pos:
        return None

    if t == 'rfi':
        return advise('rfi', pos, h)
    if t == 'facing_open':
        return advise('facing_open', pos, h, opener_pos=situation.get('opener_pos'))
    if t == 'facing_3bet':
        return advise('facing_3bet', pos, h, threebetter_pos=situation.get('threebetter_pos'))
    if t == 'facing_4bet':
        return advise('facing_4bet', pos, h, fourbetter_pos=situation.get('fourbetter_pos'))
    if t == 'squeeze':
        return advise('squeeze', pos, h, opener_pos=situation.get('opener_pos'))

    return None


def hero_action_simple(situation: Dict) -> str:
    """Convierte la acción real de Hero a una etiqueta simple comparable."""
    t = situation.get('type')
    first = situation.get('hero_first_action')

    if t == 'rfi':
        return 'raise' if first == 'raises' else 'fold'

    if t == 'facing_open':
        if first == 'folds': return 'fold'
        if first == 'calls': return 'call'
        if first == 'raises': return 'threebet'

    if t == 'facing_3bet':
        if first == 'folds': return 'fold'
        if first == 'calls': return 'call'
        if first == 'raises': return 'fourbet'

    if t == 'facing_4bet':
        if first == 'folds': return 'fold'
        if first == 'calls': return 'call'
        if first == 'raises': return 'fivebet'

    if t == 'squeeze':
        if first == 'folds': return 'fold'
        if first == 'calls': return 'call'
        if first == 'raises': return 'squeeze'

    return 'unknown'


def recommended_to_simple(recommendation: Dict) -> str:
    """Convierte el output del advisor a la etiqueta simple."""
    if not recommendation:
        return 'unknown'
    action = recommendation.get('action', '').upper()
    if 'FOLD' in action:
        return 'fold'
    if 'CALL' in action and 'JAM' not in action:
        return 'call'
    if 'RAISE' in action:
        return 'raise'
    if '3-BET' in action or 'SQUEEZE' in action:
        return 'threebet' if 'SQUEEZE' not in action else 'squeeze'
    if '4-BET' in action:
        return 'fourbet'
    if '5-BET' in action or 'JAM' in action:
        return 'fivebet'
    if 'MIXED' in action or '50/50' in action or '50%' in action:
        return 'mixed'
    return 'unknown'


def compare_to_gto(hand: Hand) -> Optional[Dict]:
    """Compara la decisión preflop con la recomendación GTO."""
    situation = classify_preflop_situation(hand)
    if situation.get('type') not in ('rfi', 'facing_open', 'facing_3bet', 'facing_4bet', 'squeeze'):
        return None

    recommendation = gto_recommendation(situation)
    if not recommendation:
        return None

    actual = hero_action_simple(situation)
    recommended = recommended_to_simple(recommendation)

    # MIXED: aceptar ambas opciones como correctas
    matches = (actual == recommended) or (recommendation.get('role') == 'mixed' and actual in ('raise', 'fold'))

    return {
        'situation': situation,
        'recommendation': recommendation,
        'recommended': recommended,
        'actual': actual,
        'match': matches,
    }
