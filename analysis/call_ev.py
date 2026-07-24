"""
Análisis de EV de calls (equity vs RANGO del villain).

Para cada call postflop calculamos:
- El rango estimado del villain según su line preflop + acciones postflop
- Tu equity vs ese rango (no vs su mano puntual)
- EV teórico del call: equity × pot - (1-equity) × call
- Resultado real
- Variance (real - esperado)

Diferencia con análisis vs mano puntual:
- Refleja cómo deberías decidir realmente (sin info perfecta)
- Una mano que te llevó cooler puede haber sido +EV vs rango
- Más realista para detectar leaks reales

Limitaciones honestas:
- El "rango estimado" es heurístico, no perfecto
- Asume rangos típicos GTO 6-max 100bb
- Multi-way simplificado a HU
- No considera implied odds ni reverse implied odds
- Si el villain mostró cartas, igual usamos rango (no su mano específica)
"""

from typing import List, Optional, Dict, Tuple, Set
from core.models import Hand, Card, Action
from core.equity import equity_vs_range, hand_label_to_combos, range_to_combos
from core.evaluator import evaluate_7card
from core import ranges_advanced as _ra
from analysis.lines import _action_contribution, _initial_street_invested
from core.pool_profiles import profile_for_stake
from core.weighted_ranges import equity_vs_weighted_range, filter_by_action, weighted_from_range_dict

CALL_EV_MODEL_VERSION = 'pedagogical_weighted_range_v2'


def _board_at_street(hand: Hand, street: str) -> Optional[List[Card]]:
    """Devuelve las cartas comunes visibles en una street específica."""
    if street == 'preflop':
        return []
    if street == 'flop' and hand.flop:
        return list(hand.flop)
    if street == 'turn' and hand.flop and hand.turn:
        return list(hand.flop) + [hand.turn]
    if street == 'river' and hand.flop and hand.turn and hand.river:
        return list(hand.flop) + [hand.turn, hand.river]
    return None


def _get_villain_showdown_cards(hand: Hand) -> Dict[str, List[Card]]:
    """Devuelve {player_name: [cartas]} para todos los villains que mostraron en showdown."""
    result = {}
    for player_name, cards in (hand.shows or {}).items():
        if player_name == hand.hero:
            continue
        if cards and len(cards) == 2:
            result[player_name] = list(cards)
    return result


def _calls_with_villain_info(hand: Hand) -> List[Dict]:
    """
    Encuentra calls del hero post-flop.

    Para cada call, identifica:
    - El villain principal (el que apostó/raisó antes)
    - Las acciones del villain hasta ese punto

    Devuelve lista de:
    {
      street, call_amount, pot_before_call,
      villain_name, villain_pos,
      villain_actions_pre_call: lista de acciones del villain hasta el call,
    }
    """
    if not hand.hero_cards:
        return []

    results = []

    streets = [('flop', hand.flop_actions or []),
               ('turn', hand.turn_actions or []),
               ('river', hand.river_actions or [])]

    # Acumular contexto de acciones de cada villain
    villain_lines = {}  # {player: {'preflop': [...], 'flop': [...], 'turn': [...], 'river': [...]}}
    if hand.preflop_actions:
        for a in hand.preflop_actions:
            if a.player != hand.hero:
                villain_lines.setdefault(a.player, {'preflop': [], 'flop': [], 'turn': [], 'river': []})
                villain_lines[a.player]['preflop'].append(a.action)

    for street_name, actions in streets:
        if not actions:
            continue

        pot_at_street_start = _approx_pot_at_street_start(hand, street_name)
        current_pot = pot_at_street_start

        # Acumular acciones de villains en esta street ANTES de cada call de hero
        street_villain_actions = {}  # {player: [{'action': str, 'size_pct': float|None}]}

        street_invested = _initial_street_invested(hand, street_name)
        for idx, action in enumerate(actions):
            # Hero call → registrar
            if action.action == 'calls' and action.player == hand.hero:
                call_amount = action.amount or 0
                pot_won_if_win = current_pot

                # Identificar villain que apostó/raisó antes
                villain_name = None
                for a in reversed(actions[:idx]):
                    if a.action in ('bets', 'raises') and a.player != hand.hero:
                        villain_name = a.player
                        break

                if not villain_name:
                    continue

                villain_pos = hand.position_of(villain_name)

                # Snapshot de las acciones del villain hasta este punto
                villain_full_line = dict(villain_lines.get(villain_name, {}))
                villain_full_line[street_name] = list(street_villain_actions.get(villain_name, []))

                results.append({
                    'street': street_name,
                    'call_amount': call_amount,
                    'pot_before_call': pot_won_if_win,
                    'villain_name': villain_name,
                    'villain_pos': villain_pos,
                    'villain_line': villain_full_line,
                })

            # Acumular acciones del villain en esta street
            if action.player != hand.hero:
                size_pct = None
                if action.action in ('bets', 'raises') and current_pot > 0:
                    amount = action.amount or 0.0
                    if amount > 0:
                        size_pct = amount / current_pot * 100.0
                street_villain_actions.setdefault(action.player, []).append({
                    'action': action.action,
                    'size_pct': size_pct,
                })

            # Actualizar pot
            current_pot += _action_contribution(action, street_invested)

        # Al final de la street, registrar las acciones del villain a su acumulador
        for player, actions_list in street_villain_actions.items():
            villain_lines.setdefault(player, {'preflop': [], 'flop': [], 'turn': [], 'river': []})
            villain_lines[player][street_name] = actions_list

    return results


def _calls_with_showdown(hand: Hand) -> List[Dict]:
    """Wrapper deprecated, ahora usamos _calls_with_villain_info."""
    return _calls_with_villain_info(hand)


def _approx_pot_at_street_start(hand: Hand, street: str) -> float:
    """
    Aproxima el tamaño del pot al inicio de una street.
    Suma todas las invasiones a la pot de preflop + streets anteriores.
    """
    total = hand.sb + hand.bb

    # Preflop: usar starting pot estimado o sumar invasiones preflop
    street_invested = _initial_street_invested(hand, 'preflop')
    for a in hand.preflop_actions or []:
        total += _action_contribution(a, street_invested)
    # Antes de preflop pueden haber blinds/antes que ya estén contadas en las acciones POST_SB/POST_BB
    # Si no están, sumar blinds manualmente

    if street == 'flop':
        return total

    # Flop actions
    if hand.flop_actions:
        street_invested = _initial_street_invested(hand, 'flop')
        for a in hand.flop_actions:
            total += _action_contribution(a, street_invested)
    if street == 'turn':
        return total

    # Turn actions
    if hand.turn_actions:
        street_invested = _initial_street_invested(hand, 'turn')
        for a in hand.turn_actions:
            total += _action_contribution(a, street_invested)
    if street == 'river':
        return total

    # River actions
    if hand.river_actions:
        street_invested = _initial_street_invested(hand, 'river')
        for a in hand.river_actions:
            total += _action_contribution(a, street_invested)

    return total


# ============================================================
# ESTIMACIÓN DEL RANGO DEL VILLAIN
# ============================================================

def _hand_strength_on_board(hand_label: str, board: List[Card]) -> int:
    """
    Score de fuerza de una mano abstracta en un board concreto (0-100).
    Toma el primer combo válido (no conflict con board) y lo evalúa.
    """
    if not board or len(board) < 3:
        return 50

    combos = hand_label_to_combos(hand_label)
    if not combos:
        return 50

    board_set = set((c.rank, c.suit) for c in board)
    valid_combos = [(a, b) for a, b in combos
                    if (a.rank, a.suit) not in board_set
                    and (b.rank, b.suit) not in board_set]
    if not valid_combos:
        return 50

    a, b = valid_combos[0]
    cards = [a, b] + board
    if len(cards) < 5:
        return 50
    score = evaluate_7card(cards)
    return int(score / 7462 * 100)


def _filter_range_by_postflop_action(
    base_range: List[str],
    board: List[Card],
    actions_per_street: Dict[str, List[str]],
    current_street: str,
) -> List[str]:
    """
    Filtra el rango del villain según acciones postflop previas.

    Heurística realista (especialmente importante en sample chico como NL5):
    - 1 calle agresiva (cbet): top 50% (sigue bettando con value+algunos draws)
    - 2 calles agresivas (double barrel): top 25% (rango más polarizado)
    - 3 calles agresivas (triple barrel): top 12% (casi siempre value strong)

    El razonamiento: alguien que bettea 3 calles sin que el board favorezca
    masivamente su rango (paired, scary) tiene un rango muy estrecho de value.
    """
    if not board or len(board) < 3:
        return base_range

    streets_played = []
    for s in ['flop', 'turn', 'river']:
        if s == current_street:
            break
        if actions_per_street.get(s):
            streets_played.append(s)

    if not streets_played:
        return base_range

    filtered = list(base_range)
    aggressive_streets = sum(
        1 for s in streets_played
        if any(a in ('bets', 'raises') for a in actions_per_street.get(s, []))
    )

    if aggressive_streets == 0:
        return base_range

    # Usar el board más completo (último street antes del actual)
    last_played = streets_played[-1]
    if last_played == 'flop':
        partial_board = board[:3]
    elif last_played == 'turn':
        partial_board = board[:4]
    else:
        partial_board = board[:5]

    # Filtrado progresivo
    keep_pct = {
        1: 0.50,  # Cbet: rango medio amplio
        2: 0.25,  # Double barrel: polarizado
        3: 0.12,  # Triple barrel: muy polarizado, casi solo value
    }.get(aggressive_streets, 0.30)

    scored = [(h, _hand_strength_on_board(h, partial_board)) for h in filtered]
    scored.sort(key=lambda x: x[1], reverse=True)
    keep_n = max(int(len(scored) * keep_pct), 4)
    filtered = [h for h, _ in scored[:keep_n]]

    return filtered


def _default_range() -> List[str]:
    """Rango genérico mediano para fallback."""
    return ['AA','KK','QQ','JJ','TT','99','88','77','66','55',
            'AKs','AKo','AQs','AQo','AJs','AJo','ATs','KQs','KJs','KTs',
            'QJs','QTs','JTs','T9s','98s','87s','76s','A5s','A4s','A3s','A2s']


def estimate_villain_range_at_call(
    hand: Hand,
    villain_name: str,
    villain_pos: Optional[str],
    villain_line: Dict[str, List[str]],
    current_street: str,
) -> List[str]:
    """
    Estima el rango plausible del villain al momento del call.

    Considera:
    - Posición preflop + rol (opener / caller / 3-better)
    - Acciones postflop hasta ese punto (filtrado de fuerza)
    """
    pf_actions = villain_line.get('preflop', [])
    hero_pos = hand.hero_position()

    base_range = None

    # Determinar el rol del villain preflop
    if 'raises' in pf_actions or 'bets' in pf_actions:
        # Agresor preflop (open o 3-bet)
        if villain_pos and villain_pos in _ra.RFI:
            base_range = list(_ra.RFI[villain_pos].get('value', []))
            base_range += list(_ra.RFI[villain_pos].get('bluff', []))
            mixed = _ra.RFI[villain_pos].get('mixed_freq', {})
            base_range += [h for h, freq in mixed.items() if freq >= 30]
    elif 'calls' in pf_actions:
        # Caleó preflop. Si hero fue agresor, tomar su call range vs hero
        if hero_pos and villain_pos:
            key = f'{villain_pos}_vs_{hero_pos}'
            if key in _ra.VS_RFI:
                base_range = list(_ra.VS_RFI[key].get('call', []))

    if not base_range:
        base_range = _default_range()

    # Filtrar según acciones postflop
    board = _board_at_street(hand, current_street) or []
    filtered = _filter_range_by_postflop_action(
        base_range, board, villain_line, current_street)

    return filtered


def estimate_villain_weighted_range_at_call(
    hand: Hand,
    villain_name: str,
    villain_pos: Optional[str],
    villain_line: Dict[str, List[dict]],
    current_street: str,
) -> Dict[str, float]:
    """VersiÃ³n ponderada: frecuencias preflop + perfil exploit + filtros por acciÃ³n."""
    profile = profile_for_stake(hand.bb)
    pf_actions = _line_actions_only(villain_line.get('preflop', []))
    hero_pos = hand.hero_position()
    range_dict = None

    if 'raises' in pf_actions or 'bets' in pf_actions:
        if villain_pos and villain_pos in _ra.RFI:
            range_dict = _ra.RFI[villain_pos]
    elif 'calls' in pf_actions:
        if hero_pos and villain_pos:
            key = f'{villain_pos}_vs_{hero_pos}'
            if key in _ra.VS_RFI:
                range_dict = {
                    'call': list(_ra.VS_RFI[key].get('call', [])),
                    'mixed_freq': _ra.VS_RFI[key].get('mixed_freq', {}),
                }

    weighted = weighted_from_range_dict(range_dict or {'value': _default_range()}, profile)
    for street_name in ['flop', 'turn', 'river']:
        board = _board_at_street(hand, street_name)
        if not board:
            continue
        for action_item in villain_line.get(street_name, []):
            action_name, size_pct = _extract_action_and_size(action_item)
            if not action_name:
                continue
            weighted = filter_by_action(weighted, board, action_name, size_pct=size_pct, profile=profile)
        if street_name == current_street:
            break
    return weighted


def _line_actions_only(items) -> List[str]:
    out = []
    for it in items or []:
        if isinstance(it, dict):
            act = it.get('action')
            if act:
                out.append(act)
        elif isinstance(it, str):
            out.append(it)
    return out


def _extract_action_and_size(item) -> Tuple[Optional[str], Optional[float]]:
    if isinstance(item, dict):
        return item.get('action'), item.get('size_pct')
    if isinstance(item, str):
        return item, None
    return None, None


def _confidence_from_eq(samples: int, weight_labels: int, street: str) -> Tuple[float, str]:
    street_mult = {'flop': 1.0, 'turn': 0.9, 'river': 0.8}.get(street, 0.9)
    sample_component = min(1.0, (samples or 0) / 120.0)
    label_component = min(1.0, (weight_labels or 0) / 45.0)
    score = max(0.0, min(1.0, (0.65 * sample_component + 0.35 * label_component) * street_mult))
    if score >= 0.72:
        label = 'high'
    elif score >= 0.45:
        label = 'medium'
    else:
        label = 'low'
    return round(score, 3), label


def _showdown_result_vs_villain(
    hand: Hand,
    villain_name: str,
    villain_cards: Optional[List[Card]],
) -> Optional[bool]:
    """True if Hero beats villain at final showdown, False if loses, None if unknown/tie."""
    if not villain_cards or not hand.hero_cards:
        return None
    if not hand.flop or not hand.turn or not hand.river:
        return None
    board = list(hand.flop) + [hand.turn, hand.river]
    try:
        hero_score = evaluate_7card(list(hand.hero_cards) + board)
        villain_score = evaluate_7card(list(villain_cards) + board)
    except Exception:
        return None
    if hero_score > villain_score:
        return True
    if hero_score < villain_score:
        return False
    return None


def analyze_call_ev(hand: Hand) -> List[Dict]:
    """
    Analiza todos los calls postflop del hero usando EQUITY VS RANGO del villain.

    Para cada call, estima el rango del villain según su line preflop+postflop
    y calcula la equity de hero contra ese rango. Esto refleja cómo deberías
    decidir realmente (sin info perfecta de las cartas del villain).

    Returns lista de:
    {
      hand_id, street, hero_cards,
      board: cartas comunes al momento del call,
      pot_before_call, call_amount,
      equity: % vs el rango estimado del villain,
      pot_odds_needed: % requerido para ser +EV,
      ev_call: EV esperado del call,
      verdict: 'BUEN_CALL' | 'MAL_CALL' | 'BORDERLINE',
      range_size: cuántas manos abstractas tiene el rango estimado,
      villain_showed: True si en realidad mostró cartas (para crosscheck),
      villain_cards: cartas reales si mostró (info adicional, no usado en cálculo),
      actual_won: True si hero ganó este pot,
      luck: 'CORRIO_BIEN' | 'CORRIO_MAL' | 'NORMAL',
    }
    """
    if not hand.hero_cards or len(hand.hero_cards) != 2:
        return []

    calls = _calls_with_villain_info(hand)
    if not calls:
        return []

    results = []
    hero_won_hand = hand.hero_net is not None and hand.hero_net > 0
    villain_shows = _get_villain_showdown_cards(hand)

    for call_info in calls:
        street = call_info['street']
        call_amount = call_info['call_amount']
        pot_before = call_info['pot_before_call']
        villain_name = call_info['villain_name']
        villain_pos = call_info.get('villain_pos')
        villain_line = call_info.get('villain_line', {})

        # Board al momento del call
        board = _board_at_street(hand, street) or []
        if len(board) < 3:
            continue

        # Estimar rango villain ponderado por perfil/pool y acciones.
        weighted_range = estimate_villain_weighted_range_at_call(
            hand, villain_name, villain_pos, villain_line, street)

        if not weighted_range:
            continue

        # Calcular equity vs rango ponderado
        try:
            eq = equity_vs_weighted_range(
                list(hand.hero_cards), weighted_range, board,
                max_labels=70, max_runouts_per_combo=150)
            equity = eq['hero'] + eq['tie'] / 2
            samples = eq['samples']
            confidence_score, confidence_label = _confidence_from_eq(
                samples=samples, weight_labels=len(weighted_range), street=street)
        except Exception:
            continue

        if samples == 0:
            continue

        # Pot odds requeridas
        if call_amount + pot_before > 0:
            pot_odds = call_amount / (call_amount + pot_before)
        else:
            pot_odds = 0

        # EV del call: equity × pot_before − (1 − equity) × call_amount
        ev_call = equity * (pot_before + call_amount) - (1 - equity) * call_amount

        # Veredicto
        if equity > pot_odds + 0.05:
            verdict = 'BUEN_CALL'
        elif equity < pot_odds - 0.05:
            verdict = 'MAL_CALL'
        else:
            verdict = 'BORDERLINE'

        villain_cards = villain_shows.get(villain_name)
        actual_won = _showdown_result_vs_villain(hand, villain_name, villain_cards)
        if actual_won is None:
            # Fallback legacy: resultado global de la mano.
            actual_won = hero_won_hand

        # Luck (solo si villain mostró cartas, podemos saber si ganó)
        if verdict == 'MAL_CALL' and actual_won:
            luck = 'CORRIO_BIEN'
        elif verdict == 'BUEN_CALL' and not actual_won:
            luck = 'CORRIO_MAL'
        else:
            luck = 'NORMAL'

        results.append({
            'hand_id': hand.hand_id,
            'street': street,
            'hero_cards': hand.hero_cards,
            'villain_cards': villain_cards,
            'villain_name': villain_name,
            'villain_showed': villain_name in villain_shows,
            'board': board,
            'pot_before_call': round(pot_before, 2),
            'call_amount': round(call_amount, 2),
            'equity': round(equity * 100, 1),
            'pot_odds_needed': round(pot_odds * 100, 1),
            'ev_call': round(ev_call, 2),
            'verdict': verdict,
            'range_size': samples,
            'range_profile': profile_for_stake(hand.bb).get('label'),
            'ev_model': CALL_EV_MODEL_VERSION,
            'confidence_score': confidence_score,
            'confidence_label': confidence_label,
            'actual_won': actual_won,
            'luck': luck,
        })

    return results



def aggregate_call_ev(hands: List[Hand]) -> Dict:
    """
    Agrega análisis de calls sobre múltiples manos.

    Returns:
    {
      total_calls: N,
      good_calls: N con EV+,
      bad_calls: N con EV-,
      borderline: N,
      total_pot_won: $ ganado en showdowns donde calleó (real),
      total_ev: $ esperado por equity,
      variance: real - esperado (positivo = corrió bien, neg = corrió mal),
      by_street: {flop, turn, river}: stats,
      individual_calls: lista completa para drilldown,
    }
    """
    all_calls = []
    for h in hands:
        try:
            calls = analyze_call_ev(h)
            all_calls.extend(calls)
        except Exception:
            continue

    if not all_calls:
        return {
            'total_calls': 0,
            'good_calls': 0,
            'bad_calls': 0,
            'borderline': 0,
            'avg_confidence': 0,
            'high_confidence': 0,
            'low_confidence': 0,
            'total_pot_won': 0,
            'total_ev': 0,
            'variance': 0,
            'by_street': {},
            'individual_calls': [],
        }

    good = sum(1 for c in all_calls if c['verdict'] == 'BUEN_CALL')
    bad = sum(1 for c in all_calls if c['verdict'] == 'MAL_CALL')
    borderline = sum(1 for c in all_calls if c['verdict'] == 'BORDERLINE')
    high_conf = sum(1 for c in all_calls if c.get('confidence_label') == 'high')
    low_conf = sum(1 for c in all_calls if c.get('confidence_label') == 'low')
    avg_conf = round(sum((c.get('confidence_score') or 0.0) for c in all_calls) / len(all_calls), 3)

    # Sumar EV vs realidad
    total_ev = sum(c['ev_call'] for c in all_calls)

    # Total real
    total_real = 0.0
    for c in all_calls:
        if c['actual_won']:
            total_real += c['pot_before_call']
        else:
            total_real -= c['call_amount']

    variance = total_real - total_ev

    # Por street
    by_street = {}
    for street in ['flop', 'turn', 'river']:
        street_calls = [c for c in all_calls if c['street'] == street]
        if not street_calls:
            continue
        by_street[street] = {
            'count': len(street_calls),
            'good': sum(1 for c in street_calls if c['verdict'] == 'BUEN_CALL'),
            'bad': sum(1 for c in street_calls if c['verdict'] == 'MAL_CALL'),
            'avg_equity': round(sum(c['equity'] for c in street_calls) / len(street_calls), 1),
            'total_ev': round(sum(c['ev_call'] for c in street_calls), 2),
        }

    return {
        'total_calls': len(all_calls),
        'good_calls': good,
        'bad_calls': bad,
        'borderline': borderline,
        'avg_confidence': avg_conf,
        'high_confidence': high_conf,
        'low_confidence': low_conf,
        'total_pot_won': round(total_real, 2),
        'total_ev': round(total_ev, 2),
        'variance': round(variance, 2),
        'by_street': by_street,
        'individual_calls': all_calls,
    }


def aggregate_call_ev_cached(stake: float = None, filter_hand_ids: list = None) -> Dict:
    """
    Versión rápida de aggregate_call_ev que lee desde DB cacheada.
    Soporta filtros de stake y sesión.
    """
    from db import sqlite_store

    where_clauses = []
    params = []
    if stake is not None:
        where_clauses.append("h.bb = ?")
        params.append(stake)
    if filter_hand_ids is not None:
        if not filter_hand_ids:
            return {
                'total_calls': 0, 'good_calls': 0, 'bad_calls': 0, 'borderline': 0,
                'avg_confidence': 0, 'high_confidence': 0, 'low_confidence': 0,
                'total_pot_won': 0, 'total_ev': 0, 'variance': 0,
                'by_street': {}, 'individual_calls': [],
            }
        placeholders = ','.join('?' * len(filter_hand_ids))
        where_clauses.append(f"c.hand_id IN ({placeholders})")
        params.extend(filter_hand_ids)
    where_sql = (" WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    rows = sqlite_store.query(f"""
        SELECT c.*
        FROM call_ev_cache c
        JOIN hands h ON c.hand_id = h.hand_id
        {where_sql}
        ORDER BY c.ev_call ASC
    """, tuple(params))

    if not rows:
        return {
            'total_calls': 0, 'good_calls': 0, 'bad_calls': 0, 'borderline': 0,
            'avg_confidence': 0, 'high_confidence': 0, 'low_confidence': 0,
            'total_pot_won': 0, 'total_ev': 0, 'variance': 0,
            'by_street': {}, 'individual_calls': [],
        }

    # Convertir rows a dicts compatibles con el template
    all_calls = []
    for r in rows:
        all_calls.append({
            'hand_id': r['hand_id'],
            'street': r['street'],
            'hero_cards': r['hero_cards'],
            'villain_cards': r['villain_cards'],
            'villain_name': r['villain_name'],
            'villain_showed': bool(r['villain_showed']),
            'board': r['board'],
            'pot_before_call': r['pot_before_call'],
            'call_amount': r['call_amount'],
            'equity': r['equity'],
            'pot_odds_needed': r['pot_odds_needed'],
            'ev_call': r['ev_call'],
            'verdict': r['verdict'],
            'range_size': r['range_size'],
            'range_profile': r.get('range_profile') or 'GTO / neutral',
            'ev_model': r.get('ev_model') or 'pedagogical_range',
            'confidence_score': r.get('confidence_score'),
            'confidence_label': r.get('confidence_label') or 'low',
            'actual_won': bool(r['actual_won']),
            'luck': r['luck'],
        })

    good = sum(1 for c in all_calls if c['verdict'] == 'BUEN_CALL')
    bad = sum(1 for c in all_calls if c['verdict'] == 'MAL_CALL')
    borderline = sum(1 for c in all_calls if c['verdict'] == 'BORDERLINE')
    high_conf = sum(1 for c in all_calls if c.get('confidence_label') == 'high')
    low_conf = sum(1 for c in all_calls if c.get('confidence_label') == 'low')
    avg_conf = round(sum((c.get('confidence_score') or 0.0) for c in all_calls) / len(all_calls), 3)

    total_ev = sum(c['ev_call'] for c in all_calls)
    total_real = 0.0
    for c in all_calls:
        if c['actual_won']:
            total_real += c['pot_before_call']
        else:
            total_real -= c['call_amount']
    variance = total_real - total_ev

    by_street = {}
    for street in ['flop', 'turn', 'river']:
        street_calls = [c for c in all_calls if c['street'] == street]
        if not street_calls:
            continue
        by_street[street] = {
            'count': len(street_calls),
            'good': sum(1 for c in street_calls if c['verdict'] == 'BUEN_CALL'),
            'bad': sum(1 for c in street_calls if c['verdict'] == 'MAL_CALL'),
            'avg_equity': round(sum(c['equity'] for c in street_calls) / len(street_calls), 1),
            'total_ev': round(sum(c['ev_call'] for c in street_calls), 2),
        }

    return {
        'total_calls': len(all_calls),
        'good_calls': good,
        'bad_calls': bad,
        'borderline': borderline,
        'avg_confidence': avg_conf,
        'high_confidence': high_conf,
        'low_confidence': low_conf,
        'total_pot_won': round(total_real, 2),
        'total_ev': round(total_ev, 2),
        'variance': round(variance, 2),
        'by_street': by_street,
        'individual_calls': all_calls,
    }
