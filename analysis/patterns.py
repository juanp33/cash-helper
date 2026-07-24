"""
Detección de patrones agregados.

Esta es la magia que escala con más manos: en vez de evaluar una mano,
detectamos tendencias en el conjunto de todas tus decisiones.

Con 100 manos: tendencias preliminares
Con 1000 manos: patrones claros
Con 10000+ manos: leaks específicos por situación
"""

from collections import defaultdict
from typing import List, Dict
from db import sqlite_store


def aggregate_stats(stake: float = None, filter_hand_ids: list = None) -> Dict:
    """Stats globales desde la DB. Versión optimizada.

    Args:
      stake: si se pasa un valor de BB (ej 0.02 o 0.05), filtra solo ese nivel.
             None = todas las manos (todos los stakes mezclados).
      filter_hand_ids: si se pasa, filtra solo esas manos específicas (ej por sesión).
    """
    # Calcular stats simples con SQL (rápido, sin cargar JSON)
    where_clauses = ["hero IS NOT NULL", "bb > 0"]
    params = []
    if stake is not None:
        where_clauses.append("bb = ?")
        params.append(stake)
    if filter_hand_ids is not None:
        if not filter_hand_ids:
            return {'total_hands': 0, 'total_net': 0, 'bb_per_100': 0,
                    'total_rake': 0, 'bb': stake or 0.02,
                    'vpip': 0, 'pfr': 0, 'threebet': 0,
                    'stake_filter': stake}
        placeholders = ','.join('?' * len(filter_hand_ids))
        where_clauses.append(f"hand_id IN ({placeholders})")
        params.extend(filter_hand_ids)
    where_sql = " AND ".join(where_clauses)

    # Query agregada: counts, sums, bb sums sin cargar JSON
    agg = sqlite_store.query(f"""
        SELECT
            COUNT(*) as n,
            SUM(hero_net) as total_net,
            SUM(hero_net / bb) as total_bb_won,
            SUM(CASE WHEN hero_invested > bb THEN rake ELSE 0 END) as total_rake
        FROM hands
        WHERE {where_sql}
    """, tuple(params))

    if not agg or not agg[0]['n']:
        return {'total_hands': 0, 'total_net': 0, 'bb_per_100': 0,
                'total_rake': 0, 'bb': stake or 0.02,
                'vpip': 0, 'pfr': 0, 'threebet': 0,
                'stake_filter': stake}

    r = agg[0]
    n = r['n']
    total_net = r['total_net'] or 0
    total_bb_won = r['total_bb_won'] or 0
    total_rake = r['total_rake'] or 0
    bb_per_100 = total_bb_won / n * 100 if n else 0

    # Para VPIP/PFR/3bet sí necesitamos cargar las manos (acceso a actions)
    # Pero solo cargamos las que vamos a usar
    from db.sqlite_store import all_hands_filtered
    hands = all_hands_filtered(stake=stake, filter_hand_ids=filter_hand_ids)

    vpip = sum(1 for h in hands if _hero_voluntarily_in(h))
    pfr = sum(1 for h in hands if _hero_raised_preflop(h))
    threebet_count = sum(1 for h in hands if _hero_3bet(h))
    threebet_opps = sum(1 for h in hands if _hero_3bet_opportunity(h))

    # bb representativo: si filtramos por stake, ese; si no, el más común
    if stake is not None:
        bb_repr = stake
    else:
        from collections import Counter
        bb_counter = Counter(round(h.bb, 4) for h in hands)
        bb_repr = bb_counter.most_common(1)[0][0] if bb_counter else 0.02

    return {
        'total_hands': n,
        'total_net': total_net,
        'bb_per_100': bb_per_100,
        'total_rake': total_rake,
        'vpip': vpip / n * 100 if n else 0,
        'pfr': pfr / n * 100 if n else 0,
        'threebet': threebet_count / threebet_opps * 100 if threebet_opps else 0,
        'threebet_count': threebet_count,
        'threebet_opps': threebet_opps,
        'bb': bb_repr,
        'stake_filter': stake,
    }


def get_available_stakes(filter_hand_ids: list = None) -> List[Dict]:
    """Devuelve la lista de stakes disponibles en la DB con conteo de manos.

    Args:
      filter_hand_ids: si se pasa, solo cuenta stakes dentro de esas manos
                       (útil para ver qué stakes jugaste en una sesión).

    Returns:
      Lista de dicts: [{'bb': 0.02, 'label': 'NL2', 'n': 2382}, ...]
    """
    where_clauses = ["hero IS NOT NULL", "bb > 0"]
    params = []
    if filter_hand_ids is not None:
        if not filter_hand_ids:
            return []
        placeholders = ','.join('?' * len(filter_hand_ids))
        where_clauses.append(f"hand_id IN ({placeholders})")
        params.extend(filter_hand_ids)

    rows = sqlite_store.query(f"""
        SELECT bb, COUNT(*) as n
        FROM hands
        WHERE {" AND ".join(where_clauses)}
        GROUP BY bb
        ORDER BY bb ASC
    """, tuple(params))
    stakes = []
    for r in rows:
        bb = r['bb']
        # NL2 = $0.02 BB, NL5 = $0.05 BB, NL10 = $0.10 BB, etc.
        nl = int(round(bb * 100))
        stakes.append({
            'bb': bb,
            'label': f'NL{nl}',
            'n': r['n'],
        })
    return stakes


def _hero_voluntarily_in(hand):
    if not hand.hero:
        return False
    for a in hand.preflop_actions:
        if a.player == hand.hero and a.action in ('calls', 'raises') and (a.amount or a.total or 0) > 0:
            return True
    return False


def _hero_raised_preflop(hand):
    if not hand.hero:
        return False
    for a in hand.preflop_actions:
        if a.player == hand.hero and a.action == 'raises':
            return True
    return False


def _hero_3bet(hand):
    if not hand.hero:
        return False
    raises_by_others = 0
    for a in hand.preflop_actions:
        if a.action == 'raises':
            if a.player != hand.hero:
                raises_by_others += 1
            elif raises_by_others == 1:
                return True
    return False


def _hero_3bet_opportunity(hand):
    """True si Hero tuvo oportunidad de 3-betear preflop.

    Definición práctica: antes de la primera acción voluntaria de Hero
    (fold/call/raise) hubo exactamente 1 raise de otro jugador.
    Incluye spots de squeeze (hay callers en el medio).
    """
    if not hand.hero:
        return False

    raises_before_hero = 0
    for a in hand.preflop_actions:
        if a.action == 'raises' and a.player != hand.hero:
            raises_before_hero += 1

        if a.player == hand.hero and a.action in ('folds', 'calls', 'raises'):
            return raises_before_hero == 1

    return False


def _build_hand_filter(stake: float = None, filter_hand_ids: list = None):
    """Devuelve (where_extra_sql, params) para inyectar en queries que tienen JOIN con hands.
    Usa el alias 'h' (de hands).
    Si la query no tiene JOIN con hands, ver _build_subquery_filter.
    """
    clauses = []
    params = []
    if stake is not None:
        clauses.append("h.bb = ?")
        params.append(stake)
    if filter_hand_ids is not None:
        if not filter_hand_ids:
            clauses.append("1 = 0")  # vacío → 0 resultados
        else:
            placeholders = ','.join('?' * len(filter_hand_ids))
            clauses.append(f"h.hand_id IN ({placeholders})")
            params.extend(filter_hand_ids)
    return clauses, params


def _build_subquery_filter(stake: float = None, filter_hand_ids: list = None):
    """Devuelve un WHERE clause para tablas postflop_decisions/preflop_decisions
    que filtra por hand_id contra hands. Usa subquery."""
    if stake is None and filter_hand_ids is None:
        return "", []
    sub_clauses = []
    params = []
    if stake is not None:
        sub_clauses.append("bb = ?")
        params.append(stake)
    if filter_hand_ids is not None:
        if not filter_hand_ids:
            return "AND 1 = 0", []
        placeholders = ','.join('?' * len(filter_hand_ids))
        sub_clauses.append(f"hand_id IN ({placeholders})")
        params.extend(filter_hand_ids)
    sub_where = " AND ".join(sub_clauses)
    return f"AND hand_id IN (SELECT hand_id FROM hands WHERE {sub_where})", params


def gto_compliance_stats(stake: float = None, filter_hand_ids: list = None) -> Dict:
    """Métricas de cumplimiento GTO preflop."""
    extra, extra_params = _build_subquery_filter(stake, filter_hand_ids)
    # Convertir el "AND ..." a "WHERE ..." (porque no había WHERE previo)
    where_main = extra.replace("AND ", "WHERE ", 1) if extra else ""

    rows = sqlite_store.query(f"""
        SELECT situation_type, hero_pos,
               SUM(matches_gto) as matches,
               COUNT(*) as total
        FROM preflop_decisions
        {where_main}
        GROUP BY situation_type, hero_pos
    """, tuple(extra_params))
    by_situation = defaultdict(lambda: {'matches': 0, 'total': 0, 'mistakes': []})
    total_matches = 0
    total = 0

    for r in rows:
        by_situation[r['situation_type']]['matches'] += r['matches'] or 0
        by_situation[r['situation_type']]['total'] += r['total']
        total_matches += r['matches'] or 0
        total += r['total']

    # Lista de errores
    where_mistakes_clauses = ["p.matches_gto = 0"]
    mistakes_params = []
    if stake is not None:
        where_mistakes_clauses.append("h.bb = ?")
        mistakes_params.append(stake)
    if filter_hand_ids is not None:
        if not filter_hand_ids:
            where_mistakes_clauses.append("1 = 0")
        else:
            placeholders = ','.join('?' * len(filter_hand_ids))
            where_mistakes_clauses.append(f"h.hand_id IN ({placeholders})")
            mistakes_params.extend(filter_hand_ids)
    mistakes = sqlite_store.query(f"""
        SELECT p.*, h.hero_net, h.datetime
        FROM preflop_decisions p
        JOIN hands h ON p.hand_id = h.hand_id
        WHERE {" AND ".join(where_mistakes_clauses)}
        ORDER BY h.hero_net ASC
    """, tuple(mistakes_params))

    return {
        'total': total,
        'matches': total_matches,
        'pct': total_matches / total * 100 if total else 0,
        'by_situation': dict(by_situation),
        'mistakes': mistakes,
    }


def postflop_pattern_analysis(stake: float = None, filter_hand_ids: list = None) -> Dict:
    """
    Patrones agregados postflop.
    El gran insight escala con la cantidad de manos.
    """
    extra, extra_params = _build_subquery_filter(stake, filter_hand_ids)
    where_main = extra.replace("AND ", "WHERE ", 1) if extra else ""

    by_severity = sqlite_store.query(f"""
        SELECT severity, COUNT(*) as n
        FROM postflop_decisions
        {where_main}
        GROUP BY severity
    """, tuple(extra_params))

    by_board = sqlite_store.query(f"""
        SELECT board_category, severity, COUNT(*) as n
        FROM postflop_decisions
        {where_main}
        GROUP BY board_category, severity
    """, tuple(extra_params))

    by_street = sqlite_store.query(f"""
        SELECT street, severity, COUNT(*) as n
        FROM postflop_decisions
        {where_main}
        GROUP BY street, severity
    """, tuple(extra_params))

    # Tags más comunes (problemas recurrentes)
    tag_freq = defaultdict(int)
    tag_where = "WHERE severity != 'ok'" + (" " + extra if extra else "")
    tag_rows = sqlite_store.query(f"""
        SELECT concept_tags FROM postflop_decisions {tag_where}
    """, tuple(extra_params))
    for r in tag_rows:
        for tag in (r['concept_tags'] or '').split(','):
            tag = tag.strip()
            if tag and ':' not in tag:
                tag_freq[tag] += 1

    sorted_tags = sorted(tag_freq.items(), key=lambda x: -x[1])

    # Cbet stats tracker-like:
    # opportunity = Hero fue agresor PF y en flop tuvo primera decisión de bet/check.
    cbet_where = "WHERE street='flop' AND line_type IN ('cbet','check_back_cbet','gave_up_cbet')" + (" " + extra if extra else "")
    cbet_data = sqlite_store.query(f"""
        SELECT
            SUM(CASE WHEN line_type='cbet' THEN 1 ELSE 0 END) as cbets,
            COUNT(*) as opps
        FROM postflop_decisions
        {cbet_where}
    """, tuple(extra_params))

    # Fold to cbet:
    # opportunities = spots donde Hero enfrenta cbet flop del agresor PF.
    # En nuestra taxonomía, covers folds/calls explícitos y raises defensivos vs cbet.
    fold_where = "WHERE street='flop' AND (line_type IN ('fold_to_cbet','call_cbet') OR (hero_was_aggressor=0 AND facing_action='facing_bet' AND actual_action='raises'))" + (" " + extra if extra else "")
    fold_to_cbet = sqlite_store.query(f"""
        SELECT
            SUM(CASE WHEN line_type='fold_to_cbet' THEN 1 ELSE 0 END) as folds,
            COUNT(*) as opps
        FROM postflop_decisions
        {fold_where}
    """, tuple(extra_params))

    cbet_pct = 0
    cbet_opps = 0
    if cbet_data:
        cbet_pct = (cbet_data[0]['cbets'] or 0) / cbet_data[0]['opps'] * 100 if cbet_data[0]['opps'] else 0
        cbet_opps = cbet_data[0]['opps']

    fold_to_cbet_pct = 0
    fold_to_cbet_opps = 0
    if fold_to_cbet:
        fold_to_cbet_pct = (fold_to_cbet[0]['folds'] or 0) / fold_to_cbet[0]['opps'] * 100 if fold_to_cbet[0]['opps'] else 0
        fold_to_cbet_opps = fold_to_cbet[0]['opps']

    return {
        'by_severity': {r['severity']: r['n'] for r in by_severity},
        'by_board': by_board,
        'by_street': by_street,
        'top_issue_tags': sorted_tags[:10],
        'cbet_pct': cbet_pct,
        'cbet_opps': cbet_opps,
        'fold_to_cbet_pct': fold_to_cbet_pct,
        'fold_to_cbet_opps': fold_to_cbet_opps,
    }


def pnl_breakdown(stake: float = None, filter_hand_ids: list = None) -> Dict:
    """P&L por mano y posición."""
    by_hand = defaultdict(lambda: {'count': 0, 'net': 0.0})
    by_pos = defaultdict(lambda: {'count': 0, 'net': 0.0})

    where_clauses = ["hero IS NOT NULL"]
    params = []
    if stake is not None:
        where_clauses.append("bb = ?")
        params.append(stake)
    if filter_hand_ids is not None:
        if not filter_hand_ids:
            where_clauses.append("1 = 0")
        else:
            placeholders = ','.join('?' * len(filter_hand_ids))
            where_clauses.append(f"hand_id IN ({placeholders})")
            params.extend(filter_hand_ids)

    rows = sqlite_store.query(f"""
        SELECT hero_hand_label, hero_position, hero_net
        FROM hands
        WHERE {" AND ".join(where_clauses)}
    """, tuple(params))
    for r in rows:
        h = r['hero_hand_label'] or 'unknown'
        p = r['hero_position'] or 'unknown'
        net = r['hero_net'] or 0
        by_hand[h]['count'] += 1
        by_hand[h]['net'] += net
        by_pos[p]['count'] += 1
        by_pos[p]['net'] += net

    sorted_hands = sorted(by_hand.items(), key=lambda x: x[1]['net'])
    return {
        'worst_hands': sorted_hands[:10],
        'best_hands': list(reversed(sorted_hands[-10:])),
        'by_position': dict(by_pos),
    }


def detect_global_leaks(stats: Dict, gto: Dict, post: Dict) -> List[Dict]:
    """Heurísticas globales sobre toda la base de datos."""
    leaks = []
    n_hands = stats.get('total_hands', 0)

    # Solo dispara leaks con muestra mínima
    MIN_SAMPLE = 30

    if n_hands >= MIN_SAMPLE:
        if stats['vpip'] > 30:
            leaks.append({
                'severity': 'high',
                'leak': f"VPIP muy alto ({stats['vpip']:.1f}%)",
                'desc': 'Jugás demasiadas manos. Ideal 6-max: 22-28%.',
                'sample': n_hands,
            })
        elif stats['vpip'] < 18:
            leaks.append({
                'severity': 'medium',
                'leak': f"VPIP bajo ({stats['vpip']:.1f}%)",
                'desc': 'Muy tight. En 6-max podés permitirte más manos.',
                'sample': n_hands,
            })

        gap = stats['vpip'] - stats['pfr']
        if gap > 6:
            leaks.append({
                'severity': 'medium',
                'leak': f"Gap VPIP-PFR alto ({gap:.1f})",
                'desc': 'Calleás demasiado preflop. Andá a una estrategia más raise-or-fold.',
                'sample': n_hands,
            })

        if stats['threebet'] < 4:
            leaks.append({
                'severity': 'medium',
                'leak': f"3-bet bajo ({stats['threebet']:.1f}%)",
                'desc': 'Pasivo. Rango ideal: 6-10% en 6-max.',
                'sample': n_hands,
            })

    # Postflop leaks
    if post['cbet_opps'] >= 20:
        if post['cbet_pct'] > 80:
            leaks.append({
                'severity': 'medium',
                'leak': f"CBet muy alto ({post['cbet_pct']:.1f}%)",
                'desc': 'Cbeteás demasiado. En boards mojados o multiway, deberías checkear más.',
                'sample': post['cbet_opps'],
            })
        elif post['cbet_pct'] < 40:
            leaks.append({
                'severity': 'medium',
                'leak': f"CBet bajo ({post['cbet_pct']:.1f}%)",
                'desc': 'Cbeteás poco. Dejás de ganar pots fácil con range advantage.',
                'sample': post['cbet_opps'],
            })

    if post['fold_to_cbet_opps'] >= 20:
        if post['fold_to_cbet_pct'] > 60:
            leaks.append({
                'severity': 'high',
                'leak': f"Fold to cbet alto ({post['fold_to_cbet_pct']:.1f}%)",
                'desc': 'Te están explotando con cbets. Defendé más con pares medios, gutshots, etc.',
                'sample': post['fold_to_cbet_opps'],
            })

    # Tags problemáticos recurrentes
    for tag, count in post.get('top_issue_tags', [])[:3]:
        if count >= 5:
            label = _tag_to_label(tag)
            leaks.append({
                'severity': 'medium',
                'leak': f"Patrón repetido: {label}",
                'desc': f'Detectado {count} veces. Revisá las manos marcadas con este tag.',
                'sample': count,
                'tag': tag,
            })

    if gto['total'] >= MIN_SAMPLE and gto['pct'] < 70:
        leaks.append({
            'severity': 'high',
            'leak': f"GTO compliance bajo ({gto['pct']:.1f}%)",
            'desc': 'Muchas decisiones preflop fuera del rango óptimo.',
            'sample': gto['total'],
        })

    return leaks


def _tag_to_label(tag: str) -> str:
    labels = {
        'missed-pot-control': 'No usaste pot control en spots claves',
        'missed-value-cbet': 'Dejaste de cbetear con manos fuertes',
        'oversized-dry-board': 'Sizing grande en boards secos',
        'undersized-wet-board': 'Sizing chico en boards mojados',
        'bad-cbet-spot': 'CBet en spots que no favorecen tu rango',
        'fold-with-equity': 'Foldeaste con odds y outs',
        'weak-river-call': 'Calls débiles en river',
        'thin-value': 'Value bets muy finos',
        'semibluff': 'Semibluffs (a veces correcto)',
        'value-bet': 'Value bets (correcto)',
        'protection': 'Apuestas de protección',
    }
    return labels.get(tag, tag)


def _size_bucket(size_pct: float) -> str:
    """Clasifica un sizing en bucket. None si no aplica."""
    if size_pct is None or size_pct <= 0:
        return None
    if size_pct < 40:
        return 'small'  # <40% pot
    elif size_pct < 75:
        return 'medium'  # 40-75% pot
    elif size_pct < 110:
        return 'large'  # 75-110% pot
    else:
        return 'overbet'  # 110%+ pot


def fe_histogram_for_spot(line_type: str, board_category: str = None,
                          size_bucket: str = None,
                          min_n: int = 5) -> Dict:
    """Devuelve la FE realizada histórica para un tipo de spot.

    Args:
      line_type: 'cbet', 'donk', 'third_barrel', etc.
      board_category: si se pasa, filtra por categoría de board también
      size_bucket: 'small', 'medium', 'large', 'overbet' — filtra por tamaño de bet
      min_n: mínimo de muestras para considerar significativo

    Returns:
      {
        'n_total': cantidad de apuestas en este spot,
        'n_folded': cantidad que el villain foldeó,
        'fe_pct': % de FE realizada,
        'significant': True si n_total >= min_n,
      }
    """
    where_clauses = [
        "line_type = ?",
        "fe_realized IS NOT NULL",
    ]
    params = [line_type]
    if board_category:
        where_clauses.append("board_category = ?")
        params.append(board_category)
    if size_bucket:
        # Aplicar buckets de tamaño con CASE inline
        if size_bucket == 'small':
            where_clauses.append("size_pct < 40")
        elif size_bucket == 'medium':
            where_clauses.append("size_pct >= 40 AND size_pct < 75")
        elif size_bucket == 'large':
            where_clauses.append("size_pct >= 75 AND size_pct < 110")
        elif size_bucket == 'overbet':
            where_clauses.append("size_pct >= 110")

    where_sql = " AND ".join(where_clauses)

    row = sqlite_store.query(f"""
        SELECT
            COUNT(*) as n_total,
            SUM(CASE WHEN fe_realized = 1 THEN 1 ELSE 0 END) as n_folded
        FROM postflop_decisions
        WHERE {where_sql}
    """, tuple(params))

    if not row or row[0]['n_total'] == 0:
        return {'n_total': 0, 'n_folded': 0, 'fe_pct': None, 'significant': False}

    r = row[0]
    n_total = r['n_total'] or 0
    n_folded = r['n_folded'] or 0
    fe_pct = round(n_folded / n_total * 100, 1) if n_total > 0 else None

    return {
        'n_total': n_total,
        'n_folded': n_folded,
        'fe_pct': fe_pct,
        'significant': n_total >= min_n,
    }


def bluff_river_analysis(stake: float = None, filter_hand_ids: list = None,
                          min_size_pct: float = 30) -> Dict:
    """Analiza todos los bluffs/semi-bluffs que hiciste en river.

    Un bluff de river se identifica como: bet o raise en river con hand_tier débil
    (air, gutshot, weak_pair, overcards, draw_made_too_late).

    Args:
      stake: filtro de stake
      filter_hand_ids: filtro de sesión
      min_size_pct: tamaño mínimo de bet para considerar (descartar mini-bets)

    Returns:
      {
        'total': total de bluffs intentados,
        'fe_required_avg': FE promedio requerida según sizing,
        'fe_realized': % de veces que funcionó,
        'ev_total_bb': EV total acumulado en BB,
        'by_size': stats por bucket de tamaño,
        'by_board': stats por categoría de board,
        'by_tier': stats por hand tier,
        'bluffs': lista de bluffs individuales,
      }
    """
    # Tier débiles (manos sin showdown value real)
    weak_tiers = ('air', 'gutshot', 'overcards', 'weak_pair', 'middle_pair',
                  'draw', 'oesd', 'flush_draw')

    where_clauses = [
        "d.street = 'river'",
        "d.actual_action IN ('bets', 'raises')",
        "d.bet_size > 0",
        "d.pot_before > 0",
        "d.size_pct >= ?",
        f"d.hand_tier IN ({','.join('?' * len(weak_tiers))})",
        "d.fe_realized IS NOT NULL",
    ]
    params = [min_size_pct] + list(weak_tiers)

    if stake is not None:
        where_clauses.append("h.bb = ?")
        params.append(stake)
    if filter_hand_ids is not None:
        if not filter_hand_ids:
            return {
                'total': 0, 'fe_realized_pct': 0, 'fe_required_avg': 0,
                'ev_total_bb': 0, 'by_size': [], 'by_board': [],
                'by_tier': [], 'bluffs': []
            }
        placeholders = ','.join('?' * len(filter_hand_ids))
        where_clauses.append(f"d.hand_id IN ({placeholders})")
        params.extend(filter_hand_ids)

    where_sql = " AND ".join(where_clauses)

    rows = sqlite_store.query(f"""
        SELECT d.*, h.hero_cards, h.hero_net, h.flop, h.turn, h.river,
               h.hero_position, h.hero_hand_label, h.datetime, h.bb,
               h.hand_id
        FROM postflop_decisions d
        JOIN hands h ON d.hand_id = h.hand_id
        WHERE {where_sql}
        ORDER BY d.size_pct DESC, h.datetime DESC
    """, tuple(params))

    if not rows:
        return {
            'total': 0, 'fe_realized_pct': 0, 'fe_required_avg': 0,
            'ev_total_bb': 0, 'by_size': [], 'by_board': [],
            'by_tier': [], 'bluffs': []
        }

    # Calcular EV de cada bluff
    bluffs = []
    fe_required_sum = 0
    fe_realized_count = 0
    ev_total_dollars = 0

    for r in rows:
        fe_req = r['fe_required'] or 0
        fe_realized = bool(r['fe_realized'])
        bb = r['bb'] or 0.02
        bet_size = r['bet_size'] or 0
        pot_before = r['pot_before'] or 0

        # EV: cuando foldea ganás pot_before, cuando paga perdés bet_size
        # (asumimos equity ~5-15% cuando llegamos al river con bluff puro)
        equity_when_called = 0.10  # estimación conservadora
        pot_after_call = pot_before + 2 * bet_size

        if fe_realized:
            ev_dollars = pot_before  # ganaste el pot
        else:
            ev_dollars = equity_when_called * pot_after_call - bet_size

        ev_bb = ev_dollars / bb if bb > 0 else 0
        fe_required_sum += fe_req
        if fe_realized:
            fe_realized_count += 1
        ev_total_dollars += ev_dollars

        bluffs.append({
            'hand_id': r['hand_id'],
            'datetime': r['datetime'],
            'hero_cards': r['hero_cards'],
            'hero_hand_label': r['hero_hand_label'],
            'hero_position': r['hero_position'],
            'flop': r['flop'],
            'turn': r['turn'],
            'river': r['river'],
            'board_category': r['board_category'],
            'hand_tier': r['hand_tier'],
            'line_type': r['line_type'],
            'bet_size': bet_size,
            'size_pct': r['size_pct'],
            'pot_before': pot_before,
            'fe_required': fe_req,
            'fe_realized': fe_realized,
            'ev_dollars': round(ev_dollars, 3),
            'ev_bb': round(ev_bb, 1),
            'verdict': _classify_bluff_outcome(fe_req, fe_realized),
        })

    n = len(bluffs)
    fe_realized_pct = fe_realized_count / n * 100 if n > 0 else 0
    fe_required_avg = fe_required_sum / n if n > 0 else 0

    # EV total en BB usando el bb más común
    bbs = [b for b in [r['bb'] for r in rows] if b]
    avg_bb = sum(bbs) / len(bbs) if bbs else 0.02
    ev_total_bb = round(ev_total_dollars / avg_bb, 1) if avg_bb > 0 else 0

    # Agregados por bucket de tamaño
    from collections import defaultdict
    by_size_dict = defaultdict(lambda: {'n': 0, 'folded': 0, 'fe_req_sum': 0, 'ev_sum': 0})
    by_board_dict = defaultdict(lambda: {'n': 0, 'folded': 0, 'fe_req_sum': 0, 'ev_sum': 0})
    by_tier_dict = defaultdict(lambda: {'n': 0, 'folded': 0, 'fe_req_sum': 0, 'ev_sum': 0})

    for b in bluffs:
        bucket = _size_bucket(b['size_pct'])
        if bucket:
            d = by_size_dict[bucket]
            d['n'] += 1
            d['folded'] += 1 if b['fe_realized'] else 0
            d['fe_req_sum'] += b['fe_required']
            d['ev_sum'] += b['ev_bb']

        if b['board_category']:
            d = by_board_dict[b['board_category']]
            d['n'] += 1
            d['folded'] += 1 if b['fe_realized'] else 0
            d['fe_req_sum'] += b['fe_required']
            d['ev_sum'] += b['ev_bb']

        if b['hand_tier']:
            d = by_tier_dict[b['hand_tier']]
            d['n'] += 1
            d['folded'] += 1 if b['fe_realized'] else 0
            d['fe_req_sum'] += b['fe_required']
            d['ev_sum'] += b['ev_bb']

    def _summarize(d):
        result = []
        for k, v in sorted(d.items(), key=lambda x: -x[1]['n']):
            if v['n'] == 0:
                continue
            result.append({
                'name': k,
                'n': v['n'],
                'fe_realized_pct': round(v['folded'] / v['n'] * 100, 1),
                'fe_required_avg': round(v['fe_req_sum'] / v['n'], 1),
                'ev_total_bb': round(v['ev_sum'], 1),
                'ev_avg_bb': round(v['ev_sum'] / v['n'], 1),
            })
        return result

    return {
        'total': n,
        'fe_realized_pct': round(fe_realized_pct, 1),
        'fe_required_avg': round(fe_required_avg, 1),
        'ev_total_bb': ev_total_bb,
        'ev_avg_bb': round(ev_total_bb / n, 1) if n > 0 else 0,
        'edge_pct': round(fe_realized_pct - fe_required_avg, 1),
        'by_size': _summarize(by_size_dict),
        'by_board': _summarize(by_board_dict),
        'by_tier': _summarize(by_tier_dict),
        'bluffs': bluffs,
    }


def _classify_bluff_outcome(fe_required: float, fe_realized: bool) -> str:
    """Clasifica el outcome de un bluff individual."""
    if fe_realized:
        return 'success'  # foldeó, ganaste el pot
    else:
        return 'called'  # pagó/raise, perdiste la bet
