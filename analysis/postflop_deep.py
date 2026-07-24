"""
Análisis postflop profundo: cada línea (cbet, donk, c-raise, probe, etc.) se evalúa
contra sus principios específicos.

Combina:
- Detección de línea (analysis/lines.py)
- Equity real (core/equity.py)
- Texturas de board (core/boards.py)
- Fuerza de mano conceptual (core/hand_strength.py)
"""

from dataclasses import dataclass, field
from typing import List, Optional, Dict
from core.models import Hand, Action, Card
from core.boards import classify_flop, BoardTexture, is_scare_card
from core.hand_strength import evaluate_hand, HandStrength
from core.equity import equity_vs_range
from core.pool_profiles import profile_for_stake
from core.weighted_ranges import (
    equity_vs_weighted_range, filter_by_action, weighted_from_range_dict,
)
from analysis.fold_equity import calculate_fold_equity
from analysis.lines import PostflopLine, detect_hero_lines, line_label
from core.ranges_advanced import RFI, VS_RFI


@dataclass
class DeepDecision:
    """Análisis profundo de una decisión postflop específica."""
    line: PostflopLine
    hand_strength: Optional[HandStrength]
    board_texture: Optional[BoardTexture]
    equity: Optional[float]               # equity de hero vs rango estimado
    villain_range_size: int               # tamaño del rango estimado del villano

    severity: str = 'ok'                  # ok / minor / major
    concept_tags: List[str] = field(default_factory=list)
    evaluation: str = ''
    suggestion: str = ''

    # Fold Equity (solo para acciones agresivas de Hero: bets/raises)
    fe_required: Optional[float] = None   # % de FE necesario para break-even (0-100)
    fe_required_raw: Optional[float] = None
    fe_ev_if_called: Optional[float] = None
    fe_ev_realized: Optional[float] = None
    fe_multiway_players: int = 0
    fe_model: str = ''
    range_profile: str = ''
    ev_model: str = 'pedagogical'
    fe_realized: Optional[bool] = None    # True si villain foldeó, False si pagó/subió, None si no aplica


# ============================================================
# RANGOS ESTIMADOS DEL VILLANO PARA EQUITY
# ============================================================

def estimate_villain_range(hand: Hand, street: str, hero_line_type: str) -> List[str]:
    """
    Estima el rango plausible del villano basado en su línea preflop + acciones.

    Para esto usamos:
    - Su posición y la situación preflop (open, call, 3-bet, etc.)
    - Sus acciones postflop hasta ahora (filtrado por fuerza)
    """
    pf_agg = hand.preflop_aggressor()
    if pf_agg == hand.hero:
        # Villain es caller preflop
        # Tomamos su rango de call
        villain_player = _find_villain_caller(hand)
        if not villain_player:
            return _default_range()
        villain_pos = hand.position_of(villain_player)
        opener_pos = hand.position_of(pf_agg)
        if villain_pos and opener_pos:
            key = f'{villain_pos}_vs_{opener_pos}'
            if key in VS_RFI:
                return VS_RFI[key].get('call', _default_range())
    else:
        # Villain es el agresor preflop
        if not pf_agg:
            return _default_range()
        villain_pos = hand.position_of(pf_agg)
        if villain_pos and villain_pos in RFI:
            return RFI[villain_pos].get('value', _default_range())

    return _default_range()


def estimate_villain_weighted_range(hand: Hand, line: PostflopLine,
                                    profile: dict = None) -> Dict[str, float]:
    """Rango ponderado: preflop base + perfil del pool + acciones postflop previas."""
    profile = profile or profile_for_stake(hand.bb)
    street = line.street
    pf_agg = hand.preflop_aggressor()
    villain_player = _villain_for_line(hand, line, pf_agg)
    range_dict = None

    if pf_agg == hand.hero:
        if not villain_player:
            villain_player = _find_villain_caller(hand)
        villain_pos = hand.position_of(villain_player) if villain_player else None
        opener_pos = hand.position_of(pf_agg)
        key = f'{villain_pos}_vs_{opener_pos}' if villain_pos and opener_pos else None
        if key in VS_RFI:
            range_dict = {
                'call': VS_RFI[key].get('call', []),
                'mixed_freq': VS_RFI[key].get('mixed_freq', {}),
            }
    else:
        if not villain_player:
            villain_player = pf_agg
        villain_pos = hand.position_of(pf_agg) if pf_agg else None
        if villain_pos and villain_pos in RFI:
            range_dict = RFI[villain_pos]

    weighted = weighted_from_range_dict(range_dict or {'value': _default_range()}, profile)
    return _filter_weighted_until(
        hand, weighted, villain_player, line.street, profile, until_action_index=line.action_index
    )


def _filter_weighted_until(hand: Hand, weighted: Dict[str, float], villain: str,
                           until_street: str, profile: dict,
                           until_action_index: Optional[int] = None) -> Dict[str, float]:
    if not villain:
        return weighted
    for street_name in ['flop', 'turn', 'river']:
        board = hand.board_at_street(street_name)
        if not board:
            continue
        actions = hand.actions_by_street(street_name)
        if street_name == until_street and until_action_index is not None:
            actions = actions[:until_action_index]
        for idx, action in enumerate(actions):
            if action.player != villain:
                continue
            size_pct = None
            if action.action in ('bets', 'raises') and action.amount:
                from analysis.lines import _pot_at_action
                pot_before = _pot_at_action(hand, street_name, idx)
                size_pct = action.amount / pot_before * 100 if pot_before > 0 else None
            weighted = filter_by_action(weighted, board, action.action, size_pct=size_pct, profile=profile)
        if street_name == until_street:
            break
    return weighted


def _villain_for_line(hand: Hand, line: PostflopLine, pf_agg: Optional[str]) -> Optional[str]:
    """Elegir rival principal para la decision de Hero en esta accion."""
    actions = hand.actions_by_street(line.street)
    before = actions[:line.action_index]

    # Si Hero enfrenta una apuesta/subida, usar el ultimo agresor previo.
    if line.facing in ('facing_bet', 'facing_raise'):
        for act in reversed(before):
            if act.player != hand.hero and act.action in ('bets', 'raises'):
                return act.player

    # Si Hero apuesta/raisea, usar quien quede como rival preflop principal.
    if pf_agg == hand.hero:
        return _find_villain_caller(hand)
    if pf_agg and pf_agg != hand.hero:
        return pf_agg
    return None


def _find_villain_caller(hand: Hand) -> Optional[str]:
    """Encuentra al rival que caleó preflop."""
    for a in hand.preflop_actions:
        if a.player != hand.hero and a.action == 'calls' and a.amount > hand.bb:
            return a.player
    return None


def _default_range() -> List[str]:
    """Rango genérico mediano para fallback."""
    return ['AA','KK','QQ','JJ','TT','99','88','77','AKs','AKo','AQs','AQo','AJs','KQs','KJs','QJs','JTs']


# ============================================================
# ANÁLISIS POR TIPO DE LÍNEA
# ============================================================

def _calc_fold_equity(hand: Hand, line: PostflopLine) -> tuple:
    """Calcula (fe_required, fe_realized) para una línea de Hero.

    fe_required: % que necesita foldear villain para break-even (0-100)
                 = bet_size / (bet_size + pot_before) * 100
    fe_realized: True si el siguiente villain foldeó, False si pagó/subió,
                 None si no aplica (Hero no apostó/raiseó, o nadie tenía que actuar)
    """
    # Solo aplica si Hero está agrediendo (bet o raise)
    if line.hero_action not in ('bets', 'raises'):
        return None, None
    if line.bet_size <= 0 or line.pot_before <= 0:
        return None, None

    # FE requerida: precio que paga Hero / pot final tras su bet
    fe_required = line.bet_size / (line.bet_size + line.pot_before) * 100

    # FE realizada: encontrar la siguiente acción del villain tras la bet de Hero
    actions = hand.actions_by_street(line.street)
    hero_action_idx = line.action_index

    # Buscar la próxima acción de un villain
    fe_realized = None
    for act in actions[hero_action_idx + 1:]:
        if act.player == hand.hero:
            continue
        if act.action == 'folds':
            fe_realized = True
            break
        elif act.action in ('calls', 'raises'):
            fe_realized = False
            break
        # checks no debería pasar tras un bet, pero por las dudas, ignorar
    # Si nadie actuó después (puede pasar en river si Hero shovea último), fe_realized queda None

    return round(fe_required, 1), fe_realized


def analyze_line(hand: Hand, line: PostflopLine, with_equity: bool = True) -> DeepDecision:
    """Analiza una decisión postflop específica con su contexto."""

    # Hand strength
    board = hand.board_at_street(line.street)
    strength = evaluate_hand(hand.hero_cards or [], board)

    # Texture
    flop = hand.flop if hand.flop else []
    tex = classify_flop(flop) if flop else None

    # Equity
    equity_val = None
    villain_range_size = 0
    profile = profile_for_stake(hand.bb)
    if with_equity and hand.hero_cards and board:
        weighted_range = estimate_villain_weighted_range(hand, line, profile=profile)
        if weighted_range:
            eq = equity_vs_weighted_range(hand.hero_cards, weighted_range, board,
                                          max_labels=60, max_runouts_per_combo=100)
            equity_val = eq['hero'] + eq.get('tie', 0) * 0.5
            villain_range_size = eq['samples']

    # Fold Equity
    fe = calculate_fold_equity(hand, line, equity_val)

    decision = DeepDecision(
        line=line,
        hand_strength=strength,
        board_texture=tex,
        equity=equity_val,
        villain_range_size=villain_range_size,
        fe_required=fe.get('fe_required'),
        fe_realized=fe.get('fe_realized'),
        fe_required_raw=fe.get('fe_required_raw'),
        fe_ev_if_called=fe.get('fe_ev_if_called'),
        fe_ev_realized=fe.get('fe_ev_realized'),
        fe_multiway_players=fe.get('fe_multiway_players') or 0,
        fe_model=fe.get('fe_model') or '',
        range_profile=profile.get('label', 'GTO / neutral'),
        ev_model='pedagogical',
    )

    # Aplicar análisis específico por tipo de línea
    _evaluate_decision(decision, hand)

    return decision


def _evaluate_decision(d: DeepDecision, hand: Hand):
    """Genera evaluación y tags según el tipo de línea."""
    line = d.line
    strength = d.hand_strength
    tex = d.board_texture
    equity = d.equity

    tags = []
    issues = []
    severity = 'ok'

    # Tags básicos
    tags.append(f'line:{line.line_type}')
    if strength:
        tags.append(f'tier:{strength.tier}')
    if tex:
        tags.append(f'board:{tex.category}')
    tags.append(f'pos:{"IP" if line.in_position else "OOP"}')

    # ============ ANÁLISIS POR LÍNEA ESPECÍFICA ============

    if line.line_type == 'cbet':
        result = _analyze_cbet(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type == 'donk':
        result = _analyze_donk(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type == 'check_raise':
        result = _analyze_check_raise(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type in ('probe', 'probe_river'):
        result = _analyze_probe(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type == 'delayed_cbet':
        result = _analyze_delayed_cbet(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type == 'second_barrel':
        result = _analyze_second_barrel(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type == 'third_barrel':
        result = _analyze_third_barrel(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type == 'call_cbet':
        result = _analyze_call_cbet(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type in ('call_turn', 'call_river'):
        result = _analyze_call_late(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type == 'call_bet':
        result = _analyze_call_late(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type == 'fold_to_cbet':
        result = _analyze_fold_to_cbet(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type in ('fold_to_bet', 'fold_turn', 'fold_river'):
        result = _analyze_fold_late(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type in ('raise', 'raise_turn', 'raise_river'):
        result = _analyze_generic_raise(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type in ('donk_turn', 'bet_turn'):
        result = _analyze_probe(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type == 'check_back_turn':
        result = _analyze_check_turn(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type == 'check':
        result = _analyze_generic_check(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    elif line.line_type in ('check_back_cbet', 'gave_up_cbet'):
        result = _analyze_missed_cbet(d, hand)
        issues += result['issues']
        tags += result['tags']
        if result['severity'] != 'ok' and severity != 'major':
            severity = result['severity']

    d.concept_tags = tags
    d.evaluation = ' · '.join(issues) if issues else _ok_evaluation(d)
    d.severity = _calibrate_severity_by_confidence(d, severity, issues)
    if issues:
        d.suggestion = _generate_suggestion(d)
    if _low_confidence_equity(d):
        d.concept_tags.append('low_confidence_equity')
        note = " Nota: confianza baja en el equity/rango de este spot."
        d.suggestion = (d.suggestion or '') + note


# ============================================================
# ANÁLISIS ESPECÍFICOS POR LÍNEA
# ============================================================

def _analyze_cbet(d: DeepDecision, hand: Hand) -> Dict:
    """CBET: agresor preflop apuesta primer postflop."""
    issues, tags = [], []
    severity = 'ok'
    s = d.hand_strength
    tex = d.board_texture
    eq = d.equity or 0.5
    line = d.line
    fe_req = d.fe_required if d.fe_required is not None else None

    # Razón conceptual del cbet
    reason = _cbet_reason(s, tex, eq)
    tags.append(f'cbet_reason:{reason}')

    if reason == 'no_clear':
        issues.append("Cbet sin razón clara: no es value, semibluff ni cbet con range advantage.")
        severity = 'major'

    # Sizing
    if line.size_pct and tex:
        if tex.is_dry and line.size_pct > 50:
            issues.append(f"Cbet {line.size_pct:.0f}% en board seco. Sizing chico (25-33%) extrae más value de un rango ancho.")
            severity = 'minor' if severity != 'major' else severity
            tags.append('oversize_dry')
        elif tex.is_wet and line.size_pct < 50 and s and s.power >= 8:
            issues.append(f"Cbet {line.size_pct:.0f}% chico en board mojado con mano fuerte. Conviene 66%+ para proteger y extraer.")
            severity = 'minor' if severity != 'major' else severity
            tags.append('undersize_wet')

    # Equity + FE: bluffs sin respaldo suelen ser los leaks mas caros
    if s and s.tier == 'air':
        if eq < 0.34 and (fe_req is None or fe_req >= 42):
            if fe_req is None:
                issues.append(f"Cbet de bluff con equity baja ({eq*100:.0f}%) sin respaldo claro de FE.")
            else:
                issues.append(f"Cbet de bluff con equity baja ({eq*100:.0f}%) y FE exigida alta ({fe_req:.0f}%).")
            severity = 'major'
            tags.append('cbet_bad_equity')
        if d.fe_multiway_players and d.fe_multiway_players > 1 and (fe_req or 0) > 35:
            issues.append("Cbet de aire en multiway: la fold equity real cae mucho en este spot.")
            severity = 'major'
            tags.append('cbet_multiway_bluff')

    if s and s.tier in ('weak_top_pair', 'second_pair') and tex and tex.is_wet and (line.size_pct or 0) > 60:
        issues.append("Cbet grande con valor fino en board mojado: muchas veces te aisla contra rango fuerte.")
        severity = 'minor' if severity != 'major' else severity
        tags.append('thin_value_oversize')

    return {'issues': issues, 'tags': tags, 'severity': severity}


def _cbet_reason(s, tex, eq):
    if not s: return 'no_clear'
    if s.can_value_bet: return 'value'
    if s.has_draw and s.n_outs_approx >= 8: return 'semibluff'
    if s.tier in ('top_pair_good_kicker', 'top_pair_top_kicker', 'overpair') and tex and tex.is_wet:
        return 'protection'
    if s.tier == 'air' and eq > 0.45: return 'range_advantage_bluff'
    if s.tier == 'air': return 'no_clear'
    if s.tier in ('weak_top_pair', 'second_pair', 'middle_pair'): return 'thin_value'
    return 'value'


def _analyze_donk(d: DeepDecision, hand: Hand) -> Dict:
    """DONK BET: caller preflop apuesta antes que el agresor."""
    issues, tags = [], []
    severity = 'ok'
    s = d.hand_strength
    tex = d.board_texture

    tags.append('donk_bet')

    # Donks son raros en GTO. Suelen ser mejores con manos específicas:
    # - Two pair / set en boards drawy
    # - Mano fuerte que pierde value si villain checkea
    if s and s.is_strong_made:
        issues.append(f"Donk con {s.description} en board mojado puede ser ok para sacar value sin dar carta gratis.")
        # No es leak — es jugada legítima
    elif s and s.has_draw:
        issues.append("Donk con draw — generalmente check-raise es mejor (más folding equity).")
        severity = 'minor'
        tags.append('donk_draw_suboptimal')
    elif s and s.tier == 'air':
        issues.append("Donk con aire — generalmente no funciona. Villains agresores cbetean amplio y no foldean.")
        severity = 'major'
        tags.append('donk_air')
    elif s and s.tier in ('weak_top_pair', 'middle_pair', 'second_pair'):
        issues.append("Donk con pair medio — preferí check-call para mantener el pot chico.")
        severity = 'minor'

    return {'issues': issues, 'tags': tags, 'severity': severity}


def _analyze_check_raise(d: DeepDecision, hand: Hand) -> Dict:
    """CHECK-RAISE: jugada agresiva tras check."""
    issues, tags = [], []
    severity = 'ok'
    s = d.hand_strength
    tex = d.board_texture
    eq = d.equity or 0.5

    tags.append('check_raise')

    # Manos correctas para c-raise: monstruos + semibluffs con buen FE
    if s and s.is_strong_made:
        tags.append('c_raise_value')
    elif s and s.has_draw and s.n_outs_approx >= 8:
        tags.append('c_raise_semibluff')
    elif s and s.tier == 'air' and eq < 0.35:
        issues.append("Check-raise puro con aire y poca equity. Difícil que funcione vs cbet.")
        severity = 'major'
        tags.append('c_raise_bad_bluff')
    elif s and s.tier in ('weak_top_pair', 'middle_pair'):
        issues.append("Check-raise con pair medio expande el pot OOP — peligroso. Mejor call.")
        severity = 'minor'
        tags.append('c_raise_thin')

    return {'issues': issues, 'tags': tags, 'severity': severity}


def _analyze_probe(d: DeepDecision, hand: Hand) -> Dict:
    """PROBE BET: el caller toma el lead después de check flop."""
    issues, tags = [], []
    severity = 'ok'
    s = d.hand_strength
    eq = d.equity or 0.5

    tags.append('probe')

    # Probe bet GTO: necesita balanceo value/bluff. Probe puro de aire es exploitative
    # solo si el villain over-folds vs probes. Por defecto, debe tener value backing.
    if s and s.is_made_hand:
        tags.append('probe_value')
    elif s and s.has_draw:
        tags.append('probe_semibluff')
    elif s and s.tier == 'air' and eq < 0.30:
        issues.append("Probe bet con aire pura. GTO probe requiere balance: solo bluff cuando tu rango tiene también probes de value en este spot. Sin ese balance, villain te paga light.")
        severity = 'major'
        tags.append('probe_no_fe')

    return {'issues': issues, 'tags': tags, 'severity': severity}


def _analyze_delayed_cbet(d: DeepDecision, hand: Hand) -> Dict:
    """DELAYED CBET: agresor checkea flop y apuesta turn."""
    issues, tags = [], []
    severity = 'ok'
    s = d.hand_strength

    tags.append('delayed_cbet')

    # Es buena con manos que mejoraron o boards donde el cbet flop no era ideal
    if s and s.is_made_hand:
        tags.append('delayed_value')
    elif s and s.tier == 'air':
        issues.append("Delayed cbet con aire: difícil representar value cuando ya mostraste debilidad checkeando flop.")
        severity = 'minor'
        tags.append('delayed_weak')

    return {'issues': issues, 'tags': tags, 'severity': severity}


def _analyze_second_barrel(d: DeepDecision, hand: Hand) -> Dict:
    """2ND BARREL: cbet flop + bet turn."""
    issues, tags = [], []
    severity = 'ok'
    s = d.hand_strength
    eq = d.equity or 0.5
    fe_req = d.fe_required if d.fe_required is not None else None

    tags.append('second_barrel')

    # Es buena cuando:
    # - El turn no cambia mucho (sigue tu range adv)
    # - O el turn es scare card que SÍ favorece tu cbet flop
    # - O tenés equity para semibluff (draw)

    if s and s.is_strong_made:
        tags.append('barrel_value')
    elif s and s.has_draw:
        tags.append('barrel_semibluff')
    elif s and s.tier == 'air' and eq < 0.30:
        issues.append("Segundo barrel con aire y sin equity. GTO: tus barrels deben tener al menos un draw o blockers a las manos que pagan flop. Sin equity ni FE clara es -EV.")
        severity = 'major'
        tags.append('barrel_no_equity')
    elif s and s.tier == 'air' and fe_req is not None and fe_req > 48:
        issues.append(f"Segundo barrel de bluff exige demasiada FE ({fe_req:.0f}%).")
        severity = 'major'
        tags.append('barrel_fe_too_high')

    # Detectar scare card turn
    if hand.turn and hand.flop:
        if is_scare_card(hand.flop, hand.turn):
            tags.append('turn_scare_card')
        elif s and s.tier == 'air' and not s.has_draw:
            issues.append("Turn poco favorable para seguir faroleando: linea exigente sin equity extra.")
            severity = 'minor' if severity != 'major' else severity
            tags.append('barrel_bad_turn_card')

    return {'issues': issues, 'tags': tags, 'severity': severity}


def _analyze_third_barrel(d: DeepDecision, hand: Hand) -> Dict:
    """3RD BARREL: cbet + barrel + bet river. Línea muy polarizada."""
    issues, tags = [], []
    severity = 'ok'
    s = d.hand_strength
    fe_req = d.fe_required if d.fe_required is not None else None

    tags.append('third_barrel')

    # River barrel solo tiene sentido con value real (top pair+) o representación fuerte
    if s and s.is_strong_made:
        tags.append('river_value')
    elif s and s.tier == 'air':
        issues.append("3er barrel en river con aire — jugada muy arriesgada. Solo sirve si representás MUY creíblemente.")
        severity = 'major'
        tags.append('river_bluff_thin')
        if fe_req is not None and fe_req > 52:
            issues.append(f"AdemÃ¡s, ese bluff necesitaba FE muy alta ({fe_req:.0f}%).")
            tags.append('river_fe_too_high')
    elif s and s.tier in ('weak_top_pair', 'second_pair'):
        issues.append("3er barrel con mano medio — generalmente check es mejor (pot control en river).")
        severity = 'minor'

    return {'issues': issues, 'tags': tags, 'severity': severity}


def _analyze_call_cbet(d: DeepDecision, hand: Hand) -> Dict:
    """Call cbet en flop: defensa del caller."""
    issues, tags = [], []
    severity = 'ok'
    s = d.hand_strength
    eq = d.equity or 0.5
    pot_odds = d.line.facing_size / (d.line.pot_before + d.line.facing_size) if d.line.facing_size > 0 else 0.33

    tags.append('call_cbet')

    # Call con equity bajísima es leak
    if eq < pot_odds * 0.9 and not (s and s.has_draw):
        issues.append(f"Call cbet con equity {eq*100:.0f}% vs pot odds {pot_odds*100:.0f}%. Sin draws ni implied odds, es fold.")
        severity = 'minor'
        tags.append('call_bad_odds')

    return {'issues': issues, 'tags': tags, 'severity': severity}


def _analyze_call_late(d: DeepDecision, hand: Hand) -> Dict:
    """Call turn/river: spots crítticos."""
    issues, tags = [], []
    severity = 'ok'
    s = d.hand_strength

    tags.append(f'call_{d.line.street}')

    if d.line.street == 'river' and s:
        if s.tier in ('weak_top_pair', 'second_pair', 'middle_pair', 'underpair'):
            issues.append(f"Call de river con {s.description}. GTO river: necesitás bloquear el rango de value del villain o pillar bluffs específicos. Pair débil rara vez califica como bluff catcher óptimo.")
            severity = 'minor'
            tags.append('weak_river_call')

    return {'issues': issues, 'tags': tags, 'severity': severity}


def _analyze_fold_to_cbet(d: DeepDecision, hand: Hand) -> Dict:
    """Fold vs cbet flop."""
    issues, tags = [], []
    severity = 'ok'
    s = d.hand_strength
    eq = d.equity or 0.5
    pot_odds = d.line.facing_size / (d.line.pot_before + d.line.facing_size) if d.line.facing_size > 0 else 0.33

    tags.append('fold_to_cbet')

    # Fold con draw fuerte y odds OK
    if s and s.has_draw and s.n_outs_approx >= 8:
        equity_draw = s.n_outs_approx * 4 / 100  # rule of 4 para flop->river
        if equity_draw > pot_odds:
            issues.append(f"Foldeaste con {s.description} ({s.n_outs_approx} outs ~ {equity_draw*100:.0f}% equity) vs odds {pot_odds*100:.0f}%. Call era +EV.")
            severity = 'major'
            tags.append('fold_strong_draw')

    return {'issues': issues, 'tags': tags, 'severity': severity}


def _analyze_missed_cbet(d: DeepDecision, hand: Hand) -> Dict:
    """Check back / gave up cbet — el agresor preflop no apostó."""
    issues, tags = [], []
    severity = 'ok'
    s = d.hand_strength
    tex = d.board_texture

    tags.append('missed_cbet')

    # Check con value claro = leak
    if s and s.tier in ('top_pair_top_kicker', 'overpair', 'set', 'two_pair'):
        if tex and not tex.is_paired:
            issues.append(f"Checkeaste {s.description} cuando podías cbetear. Estás dejando de ganar value.")
            severity = 'minor'
            tags.append('missed_value_cbet')

    return {'issues': issues, 'tags': tags, 'severity': severity}


def _analyze_fold_late(d: DeepDecision, hand: Hand) -> Dict:
    """Fold en turn/river o fold genérico vs bet."""
    issues, tags = [], []
    severity = 'ok'
    s = d.hand_strength
    eq = d.equity or 0.5
    pot_odds = d.line.facing_size / (d.line.pot_before + d.line.facing_size) if d.line.facing_size > 0 else 0.33

    tags.append(f'fold_{d.line.street}')

    if d.line.facing_size > 0 and eq > pot_odds + 0.08:
        if s and s.has_draw and s.n_outs_approx >= 8:
            issues.append(f"Fold con draw fuerte ({s.n_outs_approx} outs) y equity {eq*100:.0f}% vs odds {pot_odds*100:.0f}%.")
            severity = 'major'
            tags.append('fold_strong_draw_late')
        else:
            issues.append(f"Fold posiblemente ajustado de más: equity {eq*100:.0f}% supera odds {pot_odds*100:.0f}%.")
            severity = 'minor'
            tags.append('fold_overdefensive')

    if d.line.street == 'river' and s and s.is_strong_made and d.line.facing_size > 0:
        issues.append("Fold river con mano fuerte: revisar blockers y sizings del rival antes de overfoldear.")
        severity = 'minor' if severity != 'major' else severity
        tags.append('strong_river_fold')

    return {'issues': issues, 'tags': tags, 'severity': severity}


def _analyze_generic_raise(d: DeepDecision, hand: Hand) -> Dict:
    """Análisis base para raises no clasificados como check-raise."""
    issues, tags = [], []
    severity = 'ok'
    s = d.hand_strength
    eq = d.equity or 0.5
    fe_req = d.fe_required if d.fe_required is not None else None

    tags.append(f'raise_{d.line.street}')

    if s and (s.is_strong_made or (s.has_draw and s.n_outs_approx >= 8)):
        tags.append('raise_value_or_semibluff')
        return {'issues': issues, 'tags': tags, 'severity': severity}

    if s and s.tier == 'air' and eq < 0.33:
        issues.append("Raise de aire con equity baja: línea de alto riesgo sin respaldo suficiente.")
        severity = 'major'
        tags.append('raise_air_low_eq')
    elif fe_req is not None and fe_req > 55 and not (s and s.is_strong_made):
        issues.append(f"Raise exige FE muy alta ({fe_req:.0f}%).")
        severity = 'minor' if severity != 'major' else severity
        tags.append('raise_fe_too_high')

    return {'issues': issues, 'tags': tags, 'severity': severity}


def _analyze_check_turn(d: DeepDecision, hand: Hand) -> Dict:
    """Check back turn del agresor: puede ser control o missed value."""
    issues, tags = [], []
    severity = 'ok'
    s = d.hand_strength

    tags.append('check_back_turn')

    if s and s.is_strong_made:
        issues.append(f"Check turn con {s.description}: podías seguir extrayendo value en muchos runouts.")
        severity = 'minor'
        tags.append('missed_value_turn')

    return {'issues': issues, 'tags': tags, 'severity': severity}


def _analyze_generic_check(d: DeepDecision, hand: Hand) -> Dict:
    """Check neutral para no dejar líneas frecuentes sin semántica."""
    issues, tags = [], []
    tags.append(f'check_{d.line.street}')
    return {'issues': issues, 'tags': tags, 'severity': 'ok'}


# ============================================================
# HELPERS
# ============================================================

def _ok_evaluation(d: DeepDecision) -> str:
    """Texto para decisiones correctas."""
    line_name = line_label(d.line.line_type)
    if d.hand_strength:
        return f"{line_name} coherente con {d.hand_strength.description}."
    return f"{line_name}: acción razonable."


def _calibrate_severity_by_confidence(d: DeepDecision, severity: str, issues: List[str]) -> str:
    """Evita falsos positivos fuertes en spots de bluff marginal."""
    if severity != 'major':
        return severity

    line = d.line.line_type
    fe_req = d.fe_required if d.fe_required is not None else None
    s = d.hand_strength

    if line in ('probe_river', 'third_barrel') and s and s.tier == 'air':
        if fe_req is None or fe_req <= 55:
            d.concept_tags.append('severity_downgraded_river_bluff')
            if issues:
                issues.append("Severidad ajustada: bluff river discutible, no claramente -EV.")
            return 'minor'

    if _low_confidence_equity(d):
        d.concept_tags.append('severity_downgraded_low_confidence')
        if issues:
            issues.append("Severidad ajustada por baja confianza del modelo en este spot.")
        return 'minor'

    return severity


def _low_confidence_equity(d: DeepDecision) -> bool:
    if d.equity is None:
        return True
    return (d.villain_range_size or 0) < 35


def _generate_suggestion(d: DeepDecision) -> str:
    """Sugerencia conceptual."""
    line = d.line.line_type
    s = d.hand_strength

    suggestions = []
    tags_str = ','.join(d.concept_tags)

    if 'oversize_dry' in tags_str:
        suggestions.append("Concepto: en boards secos, cbet 25-33% es range bet. Cobra con value thin + bluffea con frecuencia óptima sin riesgo grande.")
    if 'undersize_wet' in tags_str:
        suggestions.append("Concepto: boards mojados requieren sizing grande (66%+) para proteger value, cobrar a draws, y dar peor precio a flotantes.")
    if 'cbet_bad_equity' in tags_str:
        suggestions.append("Concepto: cbetear no es default automático. GTO chequea boards donde el rango del defender pega más fuerte. Si no tenés range advantage, checkear con todo es óptimo.")
    if 'donk_air' in tags_str:
        suggestions.append("Concepto: donk bet con aire necesita un razonamiento específico (board favorece tu rango de call). Sin eso, GTO donk = 0% y tu acción está fuera de equilibrio.")
    if 'donk_draw_suboptimal' in tags_str:
        suggestions.append("Concepto: con draw OOP, check-raise tiene más fold equity que donk bet. El donk capa tu rango de check, c/r te deja más balanceado.")
    if 'c_raise_bad_bluff' in tags_str:
        suggestions.append("Concepto: check-raise como bluff necesita equity (semibluff con draw/blockers) para defender vs 3-bet del villain. Pure bluff c/r solo funciona con FE muy alta.")
    if 'probe_no_fe' in tags_str:
        suggestions.append("Concepto: probe bet sin value backing rompe balance. GTO solo probe bluffea cuando hay value combos en tu rango que también probe en este spot.")
    if 'barrel_no_equity' in tags_str:
        suggestions.append("Concepto: barrelear turn con aire requiere o bien equity (draw, overcards), o bien blockers fuertes a las manos que pagaron flop. Sin ninguna de esas, es -EV en cualquier stake.")
    if 'river_bluff_thin' in tags_str:
        suggestions.append("Concepto: river bluff necesita: historia consistente con value, sizing creíble, blockers a value del villain, y unblockers a sus folds. Sin esos 4 elementos, no es +EV.")
    if 'fold_strong_draw' in tags_str:
        suggestions.append("Concepto: draw fuerte (FD, OESD = 8+ outs) con odds adecuadas es call o raise. La equity directa + implícita justifica continuar.")
    if 'weak_river_call' in tags_str:
        suggestions.append("Concepto: bluff catching en river requiere bloquear las manos de value del villain. Pair débil sin esos blockers tiende a perder. Usá manos con blockers como bluff catcher (ej. Ax cuando bloqueás top set).")
    if 'missed_value_cbet' in tags_str:
        suggestions.append("Concepto: con value fuerte y range advantage, cbet construye el pot. Check 'para engañar' suele perder más value del que captura.")

    return ' '.join(suggestions)


# ============================================================
# PIPELINE: analizar todas las líneas de una mano
# ============================================================

def analyze_hand_deep(hand: Hand, with_equity: bool = True) -> List[DeepDecision]:
    """Devuelve análisis profundo de TODAS las acciones de Hero."""
    lines = detect_hero_lines(hand)
    decisions = []
    for line in lines:
        d = analyze_line(hand, line, with_equity=with_equity)
        decisions.append(d)
    return decisions
