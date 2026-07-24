"""
Advanced postflop analysis: range advantage, blockers, and dynamic villain range.

This module is intentionally heuristic (not solver-accurate), but aims to remain
stable and internally consistent so the UI does not produce misleading zeros or
empty ranges in normal spots.
"""

from typing import Dict, List, Optional, Set, Tuple
import random

from analysis.lines import detect_hero_lines
from core.evaluator import evaluate_7card
from core.models import Action, Card, Hand


RANKS_ORDER = "23456789TJQKA"
SUITS = ["s", "h", "d", "c"]

# Conservative fallback only for pathological/missing preflop mapping spots.
DEFAULT_VILLAIN_RANGE = [
    "AA", "KK", "QQ", "JJ", "TT", "99", "88", "77", "66",
    "AKs", "AKo", "AQs", "AQo", "AJs", "AJo",
    "KQs", "KJs", "QJs", "JTs", "T9s", "98s", "87s",
    "A5s", "A4s", "A3s", "A2s",
]


def hand_label_to_combos(label: str) -> List[Tuple[Card, Card]]:
    """Converts 'AKs', 'AKo', 'QQ' to concrete card combos."""
    if len(label) == 2:
        r = label[0]
        combos = []
        for i, s1 in enumerate(SUITS):
            for s2 in SUITS[i + 1:]:
                combos.append((Card(r, s1), Card(r, s2)))
        return combos
    if len(label) == 3:
        r1, r2, suited = label[0], label[1], label[2]
        combos = []
        if suited == "s":
            for s in SUITS:
                combos.append((Card(r1, s), Card(r2, s)))
        else:
            for s1 in SUITS:
                for s2 in SUITS:
                    if s1 != s2:
                        combos.append((Card(r1, s1), Card(r2, s2)))
        return combos
    return []


def _copy_range_dict(range_dict: Optional[Dict]) -> Dict:
    out: Dict = {}
    for key, value in (range_dict or {}).items():
        if isinstance(value, list):
            out[key] = list(value)
        elif isinstance(value, dict):
            out[key] = dict(value)
        else:
            out[key] = value
    return out


def _label_combo_count(label: str) -> int:
    if len(label) == 2:
        return 6
    if len(label) == 3:
        return 4 if label.endswith("s") else 12
    return 0


def _range_has_content(range_dict: Optional[Dict]) -> bool:
    if not isinstance(range_dict, dict):
        return False
    for value in range_dict.values():
        if isinstance(value, list) and value:
            return True
    mixed = range_dict.get("mixed_freq")
    return isinstance(mixed, dict) and bool(mixed)


def _dedup_labels(labels: List[str]) -> List[str]:
    seen = set()
    out = []
    for label in labels:
        if label in seen:
            continue
        seen.add(label)
        out.append(label)
    return out


def _preflop_callers(hand: Hand) -> List[str]:
    callers = []
    if not hand.hero:
        return callers
    for action in hand.preflop_actions:
        if action.player == hand.hero:
            continue
        if action.action == "calls" and action.amount > 0 and action.player not in callers:
            callers.append(action.player)
    return callers


def _choose_primary_villain(hand: Hand, pf_agg: Optional[str]) -> Optional[str]:
    """Pick the villain most relevant to hero's first postflop decision."""
    if not hand.hero:
        return None

    lines = detect_hero_lines(hand)
    if lines:
        first = lines[0]
        actions = hand.actions_by_street(first.street)
        before = actions[:first.action_index]

        if first.facing in ("facing_bet", "facing_raise"):
            for action in reversed(before):
                if action.player != hand.hero and action.action in ("bets", "raises"):
                    return action.player

        if pf_agg == hand.hero:
            callers = _preflop_callers(hand)
            if callers:
                street_players = [a.player for a in actions if a.player != hand.hero]
                for player in callers:
                    if player in street_players:
                        return player
                return callers[0]

        if pf_agg and pf_agg != hand.hero:
            return pf_agg

    for action in hand.flop_actions:
        if action.player != hand.hero:
            return action.player
    return None


def expand_range_to_combos(range_dict: Dict, exclude_cards: List[Card] = None) -> List[Tuple[Card, Card]]:
    """Expands a range dict into concrete combos, excluding blocked cards."""
    exclude_set = set()
    if exclude_cards:
        exclude_set = {(c.rank, c.suit) for c in exclude_cards}

    all_combos = []

    for hands in range_dict.values():
        if isinstance(hands, list):
            for label in hands:
                for combo in hand_label_to_combos(label):
                    c1, c2 = combo
                    if (c1.rank, c1.suit) in exclude_set or (c2.rank, c2.suit) in exclude_set:
                        continue
                    all_combos.append(combo)

    mixed_freq = range_dict.get("mixed_freq", {})
    if isinstance(mixed_freq, dict):
        for label, freq_or_dict in mixed_freq.items():
            freq = freq_or_dict if isinstance(freq_or_dict, (int, float)) else freq_or_dict.get("freq", 50)
            if freq < 50:
                continue
            for combo in hand_label_to_combos(label):
                c1, c2 = combo
                if (c1.rank, c1.suit) in exclude_set or (c2.rank, c2.suit) in exclude_set:
                    continue
                all_combos.append(combo)

    return all_combos


def range_vs_range_equity_flop(
    hero_range: Dict,
    villain_range: Dict,
    board: List[Card],
    samples: int = 1000,
) -> Dict:
    """Monte Carlo equity of full hero range vs villain range on flop."""
    hero_combos = expand_range_to_combos(hero_range, exclude_cards=board)
    villain_combos = expand_range_to_combos(villain_range, exclude_cards=board)

    if not hero_combos or not villain_combos:
        return {
            "hero_equity": 0.5,
            "villain_equity": 0.5,
            "range_advantage": 0.0,
            "hero_combos": len(hero_combos),
            "villain_combos": len(villain_combos),
            "evaluated_runouts": 0,
            "has_advantage": False,
        }

    used = {(c.rank, c.suit) for c in board}
    full_deck = [Card(r, s) for r in RANKS_ORDER for s in SUITS]
    available = [c for c in full_deck if (c.rank, c.suit) not in used]

    hero_wins = 0
    ties = 0
    n_eval = 0

    for _ in range(samples):
        max_attempts = 10
        for _attempt in range(max_attempts):
            hc = random.choice(hero_combos)
            vc = random.choice(villain_combos)
            used_combos = {
                (hc[0].rank, hc[0].suit),
                (hc[1].rank, hc[1].suit),
                (vc[0].rank, vc[0].suit),
                (vc[1].rank, vc[1].suit),
            }
            if len(used_combos) == 4:
                break
        else:
            continue

        runout_avail = [c for c in available if (c.rank, c.suit) not in used_combos]
        if len(runout_avail) < 2:
            continue

        turn_river = random.sample(runout_avail, 2)
        full_board = board + turn_river

        hero_score = evaluate_7card(list(hc) + full_board)
        villain_score = evaluate_7card(list(vc) + full_board)

        if hero_score > villain_score:
            hero_wins += 1
        elif hero_score == villain_score:
            ties += 1
        n_eval += 1

    if n_eval == 0:
        return {
            "hero_equity": 0.5,
            "villain_equity": 0.5,
            "range_advantage": 0.0,
            "hero_combos": len(hero_combos),
            "villain_combos": len(villain_combos),
            "evaluated_runouts": 0,
            "has_advantage": False,
        }

    hero_eq = (hero_wins + ties / 2) / n_eval
    villain_eq = 1 - hero_eq
    ra = hero_eq - 0.5

    return {
        "hero_equity": hero_eq,
        "villain_equity": villain_eq,
        "range_advantage": ra,
        "hero_combos": len(hero_combos),
        "villain_combos": len(villain_combos),
        "evaluated_runouts": n_eval,
        "has_advantage": ra > 0.03,
        "verdict": _ra_verdict(ra),
    }


def _ra_verdict(ra: float) -> str:
    if ra > 0.10:
        return "Hero tiene fuerte range advantage"
    if ra > 0.05:
        return "Hero tiene range advantage moderado"
    if ra > 0.02:
        return "Hero tiene leve range advantage"
    if ra > -0.02:
        return "Rangos balanceados"
    if ra > -0.05:
        return "Villain tiene leve range advantage"
    if ra > -0.10:
        return "Villain tiene range advantage moderado"
    return "Villain tiene fuerte range advantage"


def analyze_blockers(
    hero_hand: List[Card],
    villain_value_range: Dict,
    villain_bluff_range: Dict,
    board: List[Card] = None,
) -> Dict:
    hero_card_set = {(c.rank, c.suit) for c in hero_hand}

    value_combos = expand_range_to_combos(villain_value_range, exclude_cards=board)
    bluff_combos = expand_range_to_combos(villain_bluff_range, exclude_cards=board)

    value_total = len(value_combos)
    bluff_total = len(bluff_combos)

    value_after = [c for c in value_combos if not _combo_conflicts(c, hero_card_set)]
    bluff_after = [c for c in bluff_combos if not _combo_conflicts(c, hero_card_set)]

    value_blocked = value_total - len(value_after)
    bluff_blocked = bluff_total - len(bluff_after)

    value_block_pct = (value_blocked / value_total * 100) if value_total > 0 else 0
    bluff_block_pct = (bluff_blocked / bluff_total * 100) if bluff_total > 0 else 0

    is_good_catcher = value_block_pct >= 15 and bluff_block_pct < 10
    is_good_bluff = value_block_pct >= 15 and bluff_block_pct < 5

    return {
        "value_blocked_pct": round(value_block_pct, 1),
        "bluff_blocked_pct": round(bluff_block_pct, 1),
        "value_combos_total": value_total,
        "value_combos_remaining": len(value_after),
        "bluff_combos_total": bluff_total,
        "bluff_combos_remaining": len(bluff_after),
        "is_good_bluff_catcher": is_good_catcher,
        "is_good_bluff": is_good_bluff,
        "interpretation": _blockers_interpretation(value_block_pct, bluff_block_pct),
    }


def _combo_conflicts(combo: Tuple[Card, Card], used_set: Set) -> bool:
    c1, c2 = combo
    return (c1.rank, c1.suit) in used_set or (c2.rank, c2.suit) in used_set


def _blockers_interpretation(value_pct: float, bluff_pct: float) -> str:
    if value_pct >= 20 and bluff_pct < 5:
        return "Excelente bluff-catcher: bloqueas mucho value del villain sin bloquear sus bluffs."
    if value_pct >= 15 and bluff_pct < 10:
        return "Bueno como bluff-catcher: tu mano bloquea mas value que bluff."
    if value_pct < 10 and bluff_pct >= 15:
        return "Mal bluff-catcher: bloqueas bluffs del villain y dejas libre su value."
    if value_pct < 5 and bluff_pct < 5:
        return "Tu mano no bloquea mucho del rango villain; call depende de pot odds puros."
    return "Bloqueo neutral."


def estimate_villain_range_dynamic(
    hand: Hand,
    until_street: str = "flop",
    initial_range: Optional[Dict] = None,
) -> Dict:
    """
    Estimate villain range and filter it by villain actions up to given street.
    """
    if not hand.flop or not hand.hero_saw_street("flop"):
        return {}

    pf_agg = hand.preflop_aggressor()
    villain = _choose_primary_villain(hand, pf_agg)
    if not villain:
        return {}

    villain_pos = hand.position_of(villain)

    if initial_range:
        current_range = _copy_range_dict(initial_range)
    else:
        current_range = _get_initial_villain_range(hand, villain, villain_pos, pf_agg)

    if not _range_has_content(current_range):
        return {}

    if until_street in ("flop", "turn", "river") and hand.flop:
        flop_actions = [a for a in hand.flop_actions if a.player == villain]
        filtered = _filter_by_street_actions(
            current_range, flop_actions, "flop", villain_is_aggressor=(pf_agg == villain)
        )
        current_range = filtered if _range_has_content(filtered) else current_range

    if until_street in ("turn", "river") and hand.turn:
        turn_actions = [a for a in hand.turn_actions if a.player == villain]
        filtered = _filter_by_street_actions(
            current_range, turn_actions, "turn", villain_is_aggressor=(pf_agg == villain)
        )
        current_range = filtered if _range_has_content(filtered) else current_range

    if until_street == "river" and hand.river:
        river_actions = [a for a in hand.river_actions if a.player == villain]
        filtered = _filter_by_street_actions(
            current_range, river_actions, "river", villain_is_aggressor=(pf_agg == villain)
        )
        current_range = filtered if _range_has_content(filtered) else current_range

    return current_range


def _get_initial_villain_range(
    hand: Hand,
    villain: str,
    villain_pos: Optional[str],
    pf_agg: Optional[str],
) -> Dict:
    """Get preflop baseline range for villain."""
    from core.ranges_advanced import RFI, VS_RFI

    if not villain_pos:
        return {}

    opener_pos = hand.position_of(pf_agg) if pf_agg else None
    hero_pos = hand.position_of(hand.hero) if hand.hero else None

    if pf_agg == villain:
        if villain_pos in RFI:
            return _copy_range_dict(RFI[villain_pos])
        if villain_pos == "BB" and hero_pos:
            bb_key = f"BB_vs_{hero_pos}"
            if bb_key in VS_RFI:
                return _copy_range_dict(VS_RFI[bb_key])
    else:
        if villain_pos and opener_pos:
            key = f"{villain_pos}_vs_{opener_pos}"
            if key in VS_RFI:
                return _copy_range_dict(VS_RFI[key])
        if villain_pos and hero_pos:
            key = f"{villain_pos}_vs_{hero_pos}"
            if key in VS_RFI:
                return _copy_range_dict(VS_RFI[key])

    return {"value": list(DEFAULT_VILLAIN_RANGE)}


def _filter_by_street_actions(
    range_dict: Dict,
    actions: List[Action],
    street: str,
    villain_is_aggressor: bool,
) -> Dict:
    """
    Soft heuristic filtering by villain action.

    Important: never collapse to an empty range because of filtering artifacts.
    """
    if not actions or not isinstance(range_dict, dict):
        return _copy_range_dict(range_dict)

    base = _copy_range_dict(range_dict)
    new_range = _copy_range_dict(base)
    list_keys = [k for k, v in base.items() if isinstance(v, list)]

    bet_or_raise = any(a.action in ("bets", "raises") for a in actions)
    check_only = all(a.action == "checks" for a in actions)
    call_no_aggression = any(a.action == "calls" for a in actions) and not bet_or_raise

    if check_only and villain_is_aggressor:
        for key in list_keys:
            hands = base.get(key, [])
            if key in ("value", "3bet_value", "4bet_value", "5bet_jam"):
                kept = [h for h in hands if h not in ("AA", "KK", "AKs", "AKo")]
                new_range[key] = kept or hands
            else:
                new_range[key] = list(hands)

    elif bet_or_raise:
        for key in list_keys:
            hands = base.get(key, [])
            if key in ("value", "3bet_value", "4bet_value", "5bet_jam"):
                new_range[key] = list(hands)
            else:
                kept = [h for h in hands if _hand_continues_postflop(h)]
                new_range[key] = kept or hands

    elif call_no_aggression:
        for key in list_keys:
            hands = base.get(key, [])
            if key in ("value", "3bet_value", "4bet_value", "5bet_jam"):
                kept = [h for h in hands if h not in ("AA", "KK")]
                new_range[key] = kept or hands
            else:
                kept = [h for h in hands if _hand_continues_postflop(h)]
                new_range[key] = kept or hands

    for key, value in list(new_range.items()):
        if isinstance(value, list):
            new_range[key] = _dedup_labels(value)

    return new_range if _range_has_content(new_range) else base


def _hand_continues_postflop(hand_label: str) -> bool:
    if len(hand_label) == 2 and hand_label[0] in "AKQJT98765":
        return True
    if hand_label.endswith("s"):
        return True
    if hand_label.endswith("o"):
        ranks = hand_label[:2]
        if "A" in ranks or "K" in ranks:
            return True
        if hand_label in ("QJo", "JTo"):
            return True
    return False


def advanced_postflop_analysis(hand: Hand) -> Dict:
    """Combined advanced postflop analysis for hand detail page."""
    if not hand.flop or not hand.hero_cards or not hand.hero_saw_street("flop"):
        return {}

    result = {}

    range_at_flop = estimate_villain_range_dynamic(hand, until_street="flop")
    range_at_turn = estimate_villain_range_dynamic(hand, until_street="turn") if hand.turn else None
    range_at_river = estimate_villain_range_dynamic(hand, until_street="river") if hand.river else None

    result["villain_range_evolution"] = {
        "flop": _summarize_range(range_at_flop),
        "turn": _summarize_range(range_at_turn) if range_at_turn else None,
        "river": _summarize_range(range_at_river) if range_at_river else None,
    }

    from core.ranges_advanced import RFI, VS_RFI

    hero_pos = hand.position_of(hand.hero)
    pf_agg = hand.preflop_aggressor()

    if pf_agg == hand.hero:
        hero_range = RFI.get(hero_pos, {})
    elif pf_agg:
        opener_pos = hand.position_of(pf_agg)
        key = f"{hero_pos}_vs_{opener_pos}" if hero_pos and opener_pos else None
        hero_range = VS_RFI.get(key, {}) if key else {}
    else:
        hero_range = {}

    if hero_range and range_at_flop:
        result["range_advantage_flop"] = range_vs_range_equity_flop(
            hero_range, range_at_flop, hand.flop, samples=500
        )

    if hand.hero_cards:
        flop_range = range_at_flop or {}
        value_range = {"value": flop_range.get("value", [])}
        bluff_range = {"bluff": flop_range.get("bluff", flop_range.get("3bet_bluff", []))}

        if value_range["value"] or bluff_range["bluff"]:
            result["blockers_flop"] = analyze_blockers(
                hand.hero_cards, value_range, bluff_range, board=hand.flop
            )

    return result


def _summarize_range(range_dict: Optional[Dict]) -> Dict:
    """Readable summary for UI."""
    if not range_dict:
        return {"combos": 0, "description": "No estimable"}

    total_combos = 0.0
    categories = {}
    for key, hands in range_dict.items():
        if isinstance(hands, list):
            n = sum(_label_combo_count(h) for h in hands)
            total_combos += n
            categories[key] = {"count": len(hands), "combos": n}

    mixed = range_dict.get("mixed_freq", {})
    if isinstance(mixed, dict) and mixed:
        mixed_combos = 0.0
        for label, freq_or_dict in mixed.items():
            freq = freq_or_dict if isinstance(freq_or_dict, (int, float)) else freq_or_dict.get("freq", 50)
            mixed_combos += _label_combo_count(label) * max(0.0, min(100.0, float(freq))) / 100.0
        total_combos += mixed_combos
        categories["mixed_freq"] = {"count": len(mixed), "combos": round(mixed_combos, 1)}

    return {
        "combos": round(total_combos, 1),
        "pct_of_range": round(total_combos / 1326 * 100, 1),
        "categories": categories,
    }
