"""
Aplicación de conceptos postflop a manos reales.

Cada acción de Hero en flop/turn/river se analiza contra los 8 principios:
1. Las 4 razones para apostar (value, semibluff, bluff puro, protección)
2. Pot control
3. Range advantage
4. Texturas
5. Sizing apropiado
6. Reacción a scare cards
7. Ajustes según tipo de villain (folding equity)
8. Línea coherente entre calles

El output: tags conceptuales por acción + evaluación + sugerencia conceptual.
"""

from dataclasses import dataclass, field
from typing import List, Optional, Dict
from core.models import Hand, Action, Card
from core.boards import classify_flop, assess_range_advantage, is_scare_card
from core.hand_strength import evaluate_hand, HandStrength


@dataclass
class PostflopDecision:
    """Una decisión postflop de Hero analizada conceptualmente."""
    street: str                          # flop/turn/river
    hero_in_position: bool
    hero_was_aggressor: bool
    hero_hand_strength: Optional[HandStrength]
    facing_action: str                   # 'first_to_act', 'facing_bet', 'facing_raise', 'facing_check'
    actual_action: str                   # 'bets', 'raises', 'calls', 'folds', 'checks'
    actual_size_pct: Optional[float]     # bet size como % del pot
    pot_before: float
    bet_size: float
    board_category: str
    board_description: str
    range_adv_favors: str                # 'hero', 'opponent', 'neutral'

    # Análisis conceptual
    concept_tags: List[str] = field(default_factory=list)
    matches_concept: bool = True         # ¿la acción es coherente con principios?
    concept_evaluation: str = ''
    suggestion: str = ''
    severity: str = 'ok'                 # 'ok', 'minor', 'major'


# ============================================================
# HELPERS DE PARSING DE ACCIONES
# ============================================================

def _hero_actions_on_street(hand: Hand, street: str) -> List[Action]:
    return [a for a in hand.actions_by_street(street) if a.player == hand.hero]


def _pot_before_street(hand: Hand, street: str) -> float:
    """Pot al inicio de la calle (aproximado: suma de all invested antes)."""
    pot = 0.0
    prev_streets = []
    for s in ['preflop', 'flop', 'turn', 'river']:
        if s == street:
            break
        prev_streets.append(s)

    # Suma blinds + acciones
    pot = hand.sb + hand.bb
    for s in prev_streets:
        for a in hand.actions_by_street(s):
            if a.action in ('calls', 'bets'):
                pot += a.amount
            elif a.action == 'raises':
                pot += a.total  # ojo: simplificación

    return pot


def _hero_position_relative(hand: Hand, street: str) -> bool:
    """¿Hero está IP (in position) en esta calle?"""
    # IP = actúa último en la calle postflop
    # En 6-max heads-up postflop, el SB/BB actúa primero (OOP), el otro actúa último (IP)
    actions = hand.actions_by_street(street)
    if not actions or not hand.hero:
        return False
    # Last to act = IP
    last_actor = actions[-1].player
    return last_actor == hand.hero


def _facing_situation(hand: Hand, street: str) -> tuple:
    """Devuelve (facing_action, bet_size_facing) para la primera decisión de Hero en la calle."""
    actions = hand.actions_by_street(street)
    if not hand.hero:
        return ('unknown', 0)

    bet_facing = 0
    for a in actions:
        if a.player == hand.hero:
            # Primera acción de Hero
            return (
                'facing_bet' if bet_facing > 0 else 'first_to_act',
                bet_facing
            )
        if a.action in ('bets', 'raises'):
            bet_facing = a.amount if a.action == 'bets' else a.total

    return ('did_not_act', 0)


# ============================================================
# ANÁLISIS PRINCIPAL POR CALLE
# ============================================================

def analyze_postflop_street(hand: Hand, street: str) -> Optional[PostflopDecision]:
    """Analiza la primera acción de Hero en la calle."""
    if not hand.hero or not hand.hero_saw_street(street):
        return None

    hero_acts = _hero_actions_on_street(hand, street)
    if not hero_acts:
        return None

    hero_first = hero_acts[0]
    board = hand.board_at_street(street)
    if not board:
        return None

    # Hand strength
    strength = evaluate_hand(hand.hero_cards or [], board)

    # Position
    ip = _hero_position_relative(hand, street)

    # Aggressor preflop
    pf_agg = hand.preflop_aggressor()
    was_agg = (pf_agg == hand.hero)

    # Facing
    facing, facing_size = _facing_situation(hand, street)

    # Pot before
    pot = _pot_before_street(hand, street)

    # Board texture (solo del flop)
    flop_only = hand.flop if hand.flop else []
    tex = classify_flop(flop_only) if flop_only else None
    board_cat = tex.category if tex else 'unknown'
    board_desc = tex.describe() if tex else ''

    # Range advantage
    raiser_pos = hand.position_of(pf_agg) if pf_agg else None
    other_player = next((s.player for s in hand.seats
                         if s.player != pf_agg and s.player != hand.hero
                         and pf_agg == hand.hero), None)
    # Si Hero fue agresor, el caller es el oponente
    if was_agg:
        # Buscar quién pagó preflop
        callers = [a.player for a in hand.preflop_actions
                   if a.action == 'calls' and a.player != hand.hero]
        caller_pos = hand.position_of(callers[-1]) if callers else None
    else:
        caller_pos = hand.position_of(hand.hero)

    if raiser_pos and caller_pos and tex:
        ra = assess_range_advantage(flop_only, raiser_pos, caller_pos)
        favors = 'hero' if (ra.flop_favors == 'raiser' and was_agg) or \
                          (ra.flop_favors == 'caller' and not was_agg) \
                 else 'opponent' if ra.flop_favors != 'neutral' else 'neutral'
    else:
        favors = 'neutral'

    # Bet size
    bet_size = 0.0
    if hero_first.action == 'bets':
        bet_size = hero_first.amount
    elif hero_first.action == 'raises':
        bet_size = hero_first.total
    size_pct = (bet_size / pot * 100) if pot > 0 and bet_size > 0 else None

    decision = PostflopDecision(
        street=street,
        hero_in_position=ip,
        hero_was_aggressor=was_agg,
        hero_hand_strength=strength,
        facing_action=facing,
        actual_action=hero_first.action,
        actual_size_pct=size_pct,
        pot_before=pot,
        bet_size=bet_size,
        board_category=board_cat,
        board_description=board_desc,
        range_adv_favors=favors,
    )

    # Aplicar análisis conceptual
    _apply_concepts(decision, hand, street, tex)

    return decision


# ============================================================
# APLICACIÓN DE LOS CONCEPTOS
# ============================================================

def _apply_concepts(d: PostflopDecision, hand: Hand, street: str, tex):
    """
    Llena los tags y evaluación conceptual.
    Aplicamos las reglas en orden de importancia.
    """
    strength = d.hero_hand_strength
    if not strength:
        return

    tags = []
    issues = []
    severity = 'ok'

    # === 1. LAS 4 RAZONES PARA APOSTAR ===
    if d.actual_action in ('bets', 'raises'):
        # ¿Por qué apostó?
        reason = _classify_betting_reason(d, strength, tex, street, hand)
        tags.append(f'bet-reason:{reason}')

        if reason == 'no_clear_reason':
            issues.append("Apuesta sin razón clara (no es value, semibluff, bluff puro creíble, ni protección).")
            severity = 'major'

        elif reason == 'thin_value':
            tags.append('thin-value')

        elif reason == 'semibluff':
            tags.append('semibluff')

        elif reason == 'bluff_low_fe':
            issues.append("Bluff sin folding equity clara. Concepto GTO: el bluff necesita un % mínimo de folds del villain para ser +EV. Si el rango calling de villain es muy ancho, tu bluff pierde valor esperado.")
            severity = 'major'

        elif reason == 'protection':
            tags.append('protection')

        elif reason == 'value':
            tags.append('value-bet')

    # === 2. POT CONTROL ===
    if d.actual_action == 'bets' and street in ('turn', 'river'):
        # ¿Tiene mano media + scare card y siguió apostando?
        is_medium_strength = strength.tier in ('weak_top_pair', 'second_pair', 'middle_pair', 'overpair')
        if is_medium_strength and street == 'turn':
            # ¿Hubo scare card en turn?
            if hand.turn and hand.flop:
                if is_scare_card(hand.flop, hand.turn):
                    issues.append(
                        "Apostaste en turn con scare card y mano media. "
                        "Pot control (check) suele ser mejor: tu mano gana vs farol pero pierde contra continuación."
                    )
                    tags.append('missed-pot-control')
                    if severity != 'major':
                        severity = 'minor'

    # === 3. CHECK con value claro ===
    if d.actual_action == 'checks' and d.hero_was_aggressor and street == 'flop':
        # Hero fue agresor, le toca cbetear y checkea
        if strength.tier in ('top_pair_top_kicker', 'overpair', 'set', 'two_pair'):
            if d.range_adv_favors == 'hero':
                # Range advantage + manos fuertes = cbet casi siempre
                issues.append(
                    f"Checkeaste con {strength.description} en board que favorece tu rango. "
                    "Estás dejando de extraer value."
                )
                tags.append('missed-value-cbet')
                if severity != 'major':
                    severity = 'minor'

    # === 4. SIZING ===
    if d.actual_size_pct is not None and tex:
        # En boards secos donde Hero tiene range adv, sizing chico (25-40%)
        # En boards mojados, sizing grande (60%+)
        if tex.is_dry and d.range_adv_favors == 'hero':
            if d.actual_size_pct > 60:
                issues.append(
                    f"Sizing grande ({d.actual_size_pct:.0f}%) en board seco. "
                    "Conviene cbet chico (25-40%) para extraer value de un rango ancho."
                )
                tags.append('oversized-dry-board')
                if severity != 'major':
                    severity = 'minor'

        if tex.is_wet and strength.power >= 8:  # top pair or better
            if d.actual_size_pct < 50:
                issues.append(
                    f"Sizing chico ({d.actual_size_pct:.0f}%) en board mojado con mano fuerte. "
                    "Conviene sizing más grande (66%+) para proteger y extraer value."
                )
                tags.append('undersized-wet-board')
                if severity != 'major':
                    severity = 'minor'

    # === 5. RANGE ADVANTAGE: CBET MUY ALTO EN BOARDS QUE NO FAVORECEN ===
    if d.actual_action == 'bets' and d.hero_was_aggressor and street == 'flop':
        if d.range_adv_favors == 'opponent' and strength.tier == 'air':
            issues.append(
                "Cbet con aire en board que NO favorece tu rango. "
                "Es difícil que el rival foldee — mejor check."
            )
            tags.append('bad-cbet-spot')
            severity = 'major'

    # === 6. FOLDS CON ODDS RAZONABLES ===
    if d.actual_action == 'folds' and d.facing_action == 'facing_bet':
        # Pot odds aprox: facing_size / (pot + facing_size)
        pot_odds = d.bet_size / (d.pot_before + d.bet_size) if (d.pot_before + d.bet_size) > 0 else 1

        if strength.has_draw and strength.n_outs_approx >= 8:
            # Draw fuerte que se foldeó
            equity_approx = strength.n_outs_approx * 0.02 * (4 if street == 'flop' else 2)
            if equity_approx > pot_odds * 100:
                issues.append(
                    f"Foldeaste {strength.description} con odds razonables. "
                    f"Outs ~{strength.n_outs_approx}, equity ~{equity_approx:.0f}%, "
                    f"pot odds {pot_odds*100:.0f}%."
                )
                tags.append('fold-with-equity')
                if severity != 'major':
                    severity = 'minor'

    # === 7. CALL CON BLUFF CATCHER DÉBIL EN RIVER ===
    if d.actual_action == 'calls' and street == 'river' and d.facing_action == 'facing_bet':
        if strength.tier in ('weak_top_pair', 'middle_pair', 'second_pair', 'underpair'):
            issues.append(
                f"Call de river con {strength.description}. "
                "Concepto GTO: bluff catching requiere bloquear value del villain y desbloquear sus bluffs. "
                "Pair débil sin esos blockers tiene equity insuficiente vs un rango de bet bien construido."
            )
            tags.append('weak-river-call')
            if severity != 'major':
                severity = 'minor'

    # === Tagging del estado de la mano ===
    tags.append(f'tier:{strength.tier}')
    tags.append(f'board:{d.board_category}')
    tags.append(f'pos:{"IP" if d.hero_in_position else "OOP"}')
    tags.append(f'role:{"agg" if d.hero_was_aggressor else "caller"}')

    d.concept_tags = tags
    d.matches_concept = (severity == 'ok')
    d.concept_evaluation = ' · '.join(issues) if issues else 'Acción coherente con los principios.'
    d.severity = severity
    if issues:
        d.suggestion = _generate_suggestion(d, strength, tex)


def _classify_betting_reason(d: PostflopDecision, strength: HandStrength, tex, street: str, hand: Hand) -> str:
    """¿Cuál de las 4 razones explica esta apuesta?"""
    # 1. Value
    if strength.can_value_bet:
        return 'value'

    # 2. Protection (top pair / overpair en wet)
    if strength.tier in ('top_pair_good_kicker', 'top_pair_top_kicker', 'overpair') and tex and tex.is_wet:
        return 'protection'

    # 3. Semibluff (draw)
    if strength.has_draw and strength.n_outs_approx >= 8:
        return 'semibluff'

    # 4. Bluff puro
    if strength.tier == 'air':
        # ¿Tiene folding equity creíble?
        # Si hero fue agresor preflop y el board favorece su rango, FE razonable
        if d.hero_was_aggressor and d.range_adv_favors == 'hero':
            return 'bluff_with_fe'
        else:
            return 'bluff_low_fe'

    # 5. Thin value (par medio en river estático, etc.)
    if strength.tier in ('second_pair', 'middle_pair', 'weak_top_pair'):
        return 'thin_value'

    return 'no_clear_reason'


def _generate_suggestion(d: PostflopDecision, strength: HandStrength, tex) -> str:
    """Sugerencia conceptual basada en la situación."""
    suggestions = []

    if 'missed-pot-control' in d.concept_tags:
        suggestions.append("Concepto: cuando aparece overcard a tu par en turn, default a CHECK. Llegás a river barato.")

    if 'missed-value-cbet' in d.concept_tags:
        suggestions.append("Concepto: con manos fuertes y range advantage, cbet 25-33% extrae mucho value de rivales que llaman flop ancho.")

    if 'oversized-dry-board' in d.concept_tags:
        suggestions.append("Concepto: en boards secos cbet chico (~33%) extrae value de un rango más amplio. Sizing grande polariza tu rango.")

    if 'undersized-wet-board' in d.concept_tags:
        suggestions.append("Concepto: en boards mojados las draws cobran. Sizing grande (~75%) cobra value y protege.")

    if 'bad-cbet-spot' in d.concept_tags:
        suggestions.append("Concepto: cbetear no es default. Si tu rango no pega más que el del rival, mejor checkear y ver flop barato.")

    if 'bluff_low_fe' in str(d.concept_tags):
        suggestions.append("Concepto: el bluff necesita un mínimo de fold equity para ser +EV. Antes de bluffear, evaluá: ¿el rango calling del villain incluye manos que pueden foldear? ¿Tu historia es coherente con value?")

    if 'fold-with-equity' in d.concept_tags:
        suggestions.append("Concepto: con un draw fuerte y odds favorables, call o semibluff es mejor que fold.")

    if 'weak-river-call' in d.concept_tags:
        suggestions.append("Concepto: el river call óptimo bloquea el value del villain y desbloquea sus bluffs. Pair débil sin esos blockers tiene equity insuficiente. Mejor pillar bluffs con manos que bloquean los nuts.")

    return ' '.join(suggestions)
