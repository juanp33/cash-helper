"""
Stats acumuladas para gráficas de winnings, EV, y winrate.

Devuelve series temporales:
- winnings_bb: BB ganados acumulados (línea principal)
- ev_bb: BB de EV ajustado en all-ins (línea secundaria, cuando aplica)
- bb_per_100: winrate móvil cada 100 manos
"""

from typing import List, Dict, Optional
from datetime import datetime
import json
from db import sqlite_store


def _try_get_request_cache():
    """Intenta usar flask.g para cachear durante un solo request. Fallback: None."""
    try:
        from flask import g, has_request_context
        if has_request_context():
            return g
    except (ImportError, RuntimeError):
        pass
    return None


def ev_summary(stake: float = None, filter_hand_ids: list = None) -> Dict:
    """
    Resumen rápido de EV stats — versión optimizada que usa valores precomputados.
    """
    where_clauses = []
    params = []
    if stake is not None:
        where_clauses.append("bb = ?")
        params.append(stake)
    if filter_hand_ids is not None:
        if not filter_hand_ids:
            return {
                'total_hands': 0, 'total_bb_real': 0, 'total_bb_ev': 0,
                'bb_per_100_real': 0, 'bb_per_100_ev': 0,
                'allin_hands': 0, 'ev_variance_bb': 0, 'ev_variance_usd': 0,
            }
        placeholders = ','.join('?' * len(filter_hand_ids))
        where_clauses.append(f"hand_id IN ({placeholders})")
        params.extend(filter_hand_ids)

    sql = """
        SELECT
            COUNT(*) as n,
            SUM(hero_net / bb) as total_bb_real,
            SUM(CASE WHEN has_allin_showdown = 1 AND allin_ev_adjustment IS NOT NULL
                     THEN allin_ev_adjustment / bb ELSE 0 END) as ev_adj_bb,
            SUM(CASE WHEN has_allin_showdown = 1 AND allin_ev_adjustment IS NOT NULL
                     THEN allin_ev_adjustment ELSE 0 END) as ev_adj_usd,
            SUM(has_allin_showdown) as allin_count
        FROM hands
        WHERE bb > 0
    """
    if where_clauses:
        sql += " AND " + " AND ".join(where_clauses)

    rows = sqlite_store.query(sql, tuple(params))
    if not rows or not rows[0]['n']:
        return {
            'total_hands': 0, 'total_bb_real': 0, 'total_bb_ev': 0,
            'bb_per_100_real': 0, 'bb_per_100_ev': 0,
            'allin_hands': 0, 'ev_variance_bb': 0, 'ev_variance_usd': 0,
        }

    r = rows[0]
    n = r['n']
    total_bb_real = r['total_bb_real'] or 0
    ev_adj_bb = r['ev_adj_bb'] or 0
    ev_adj_usd = r['ev_adj_usd'] or 0
    total_bb_ev = total_bb_real + ev_adj_bb

    return {
        'total_hands': n,
        'total_bb_real': round(total_bb_real, 1),
        'total_bb_ev': round(total_bb_ev, 1),
        'bb_per_100_real': round(total_bb_real / n * 100, 1) if n > 0 else 0,
        'bb_per_100_ev': round(total_bb_ev / n * 100, 1) if n > 0 else 0,
        'allin_hands': r['allin_count'] or 0,
        'ev_variance_bb': round(ev_adj_bb, 1),
        'ev_variance_usd': round(ev_adj_usd, 2),
    }


def winnings_curve(filter_hand_ids: Optional[List[str]] = None, stake: float = None) -> Dict:
    """
    Genera la curva de winnings/EV.

    Args:
      filter_hand_ids: lista opcional de hand_ids específicos.
      stake: filtrar por bb específico (0.02, 0.05, etc.) o None para todos.

    Returns:
      {
        'hands': [1, 2, 3, ...],
        'cumulative_bb': [10, 8, 15, ...],     # net acumulado en BB
        'cumulative_usd': [0.20, 0.16, 0.30, ...],  # net acumulado en USD
        'ev_bb': [...],                          # All-in EV ajustado (cuando hay)
        'bb_per_100_rolling': [...],             # Winrate móvil cada 100 manos
        'sessions': [...],                       # Marcadores por día
        'total_hands': 713,
        'total_bb': 180,
        'bb_per_100': 25.1,
      }
    """
    sql = ("SELECT hand_id, datetime, hero_net, bb, pot, "
           "allin_ev_adjustment, has_allin_showdown FROM hands")
    where_clauses = []
    params_list = []
    if filter_hand_ids:
        placeholders = ','.join('?' * len(filter_hand_ids))
        where_clauses.append(f"hand_id IN ({placeholders})")
        params_list.extend(filter_hand_ids)
    if stake is not None:
        where_clauses.append("bb = ?")
        params_list.append(stake)
    if where_clauses:
        sql += " WHERE " + " AND ".join(where_clauses)
    sql += " ORDER BY datetime ASC"
    params = tuple(params_list)

    rows = sqlite_store.query(sql, params)
    if not rows:
        return _empty_result()

    hands_x = []
    cum_bb = []
    cum_usd = []
    ev_bb_series = []
    bb_per_100_rolling = []
    sessions = []

    running_bb = 0.0
    running_usd = 0.0
    running_ev_bb = 0.0
    last_date = None

    # Para rolling bb/100 usamos ventana de las últimas 100 manos
    window_bb = []

    for idx, row in enumerate(rows):
        net = row['hero_net'] or 0.0
        bb_size = row['bb'] or 0.02

        # Convertir a BB
        net_bb = net / bb_size if bb_size > 0 else 0

        running_usd += net
        running_bb += net_bb

        # All-in EV adjustment (ya precomputado en DB, lectura instantánea)
        ev_adjustment_bb = 0.0
        if row['has_allin_showdown'] and row['allin_ev_adjustment'] is not None and bb_size > 0:
            ev_adjustment_bb = row['allin_ev_adjustment'] / bb_size
        running_ev_bb += net_bb + ev_adjustment_bb

        # Detección de sesión: nueva sesión si gap > 30 min
        if row['datetime']:
            try:
                dt = datetime.fromisoformat(row['datetime'])
                if last_date is None or (dt - last_date).total_seconds() > 1800:
                    sessions.append({'hand_idx': idx + 1, 'date': dt.strftime('%d-%m %H:%M')})
                last_date = dt
            except (ValueError, TypeError):
                pass

        hands_x.append(idx + 1)
        cum_bb.append(round(running_bb, 2))
        cum_usd.append(round(running_usd, 3))
        ev_bb_series.append(round(running_ev_bb, 2))

        # Ventana rolling 100 manos
        window_bb.append(net_bb)
        if len(window_bb) > 100:
            window_bb.pop(0)
        if len(window_bb) >= 50:  # Necesitamos al menos 50 manos para empezar
            avg_bb = sum(window_bb) / len(window_bb)
            rolling_bb_per_100 = avg_bb * 100  # promedio bb por mano × 100 = bb/100
            bb_per_100_rolling.append(round(rolling_bb_per_100, 1))
        else:
            bb_per_100_rolling.append(None)

    total_hands = len(rows)
    total_bb = running_bb
    total_usd = running_usd
    bb_per_100 = (total_bb / total_hands * 100) if total_hands > 0 else 0

    return {
        'hands': hands_x,
        'cumulative_bb': cum_bb,
        'cumulative_usd': cum_usd,
        'ev_bb': ev_bb_series,
        'bb_per_100_rolling': bb_per_100_rolling,
        'sessions': sessions,
        'total_hands': total_hands,
        'total_bb': round(total_bb, 1),
        'total_usd': round(total_usd, 2),
        'bb_per_100': round(bb_per_100, 1),
    }


def _calculate_allin_ev_adjustment(row: Dict, bb_size: float) -> float:
    """
    Calcula el ajuste EV para all-ins (en BB).

    Devuelve el ajuste en BB: positivo = corriste mal (te tocó menos que tu EV).
    """
    try:
        from analysis.allin_ev import calculate_allin_ev
        hand = sqlite_store.load_hand(row['hand_id'])
        if not hand:
            return 0.0
        result = calculate_allin_ev(hand)
        if not result:
            return 0.0
        # ev_adjustment está en USD. Convertir a BB.
        return result['ev_adjustment'] / bb_size if bb_size > 0 else 0.0
    except Exception:
        return 0.0


def _empty_result() -> Dict:
    return {
        'hands': [], 'cumulative_bb': [], 'cumulative_usd': [],
        'ev_bb': [], 'bb_per_100_rolling': [], 'sessions': [],
        'total_hands': 0, 'total_bb': 0, 'total_usd': 0, 'bb_per_100': 0,
    }


def by_session(include_hand_ids: bool = False) -> List[Dict]:
    """Stats agrupadas por sesión (día/sesión continua).

    Args:
      include_hand_ids: si True, cada sesión incluye lista de hand_ids.

    Cached por request (flask.g) para evitar recálculos múltiples.
    """
    # Cache check
    cache_key = '_by_session_full' if include_hand_ids else '_by_session_basic'
    g = _try_get_request_cache()
    if g is not None:
        cached = getattr(g, cache_key, None)
        if cached is not None:
            return cached
        # Si pidieron versión "basic" pero ya tenemos "full" en cache, derivamos
        if not include_hand_ids:
            full = getattr(g, '_by_session_full', None)
            if full is not None:
                basic = [{k: v for k, v in s.items() if k != 'hand_ids'} for s in full]
                g._by_session_basic = basic
                return basic

    rows = sqlite_store.query(
        "SELECT hand_id, datetime, hero_net, bb FROM hands ORDER BY datetime ASC"
    )

    sessions = []
    current = None

    for row in rows:
        if not row['datetime']:
            continue

        try:
            dt = datetime.fromisoformat(row['datetime'])
        except (ValueError, TypeError):
            continue

        net = row['hero_net'] or 0
        bb = row['bb'] or 0.02
        net_bb = net / bb if bb > 0 else 0

        if current is None:
            current = {
                'start': dt, 'end': dt, 'hands': 0, 'net_bb': 0,
                'net_usd': 0, 'date_label': dt.strftime('%Y-%m-%d'),
                'hand_ids': [],
            }
        elif (dt - current['end']).total_seconds() > 1800:  # gap > 30min = nueva sesión
            sessions.append(current)
            current = {
                'start': dt, 'end': dt, 'hands': 0, 'net_bb': 0,
                'net_usd': 0, 'date_label': dt.strftime('%Y-%m-%d'),
                'hand_ids': [],
            }

        current['end'] = dt
        current['hands'] += 1
        current['net_bb'] += net_bb
        current['net_usd'] += net
        current['hand_ids'].append(row['hand_id'])

    if current is not None:
        sessions.append(current)

    for s in sessions:
        # session_id = timestamp ISO del inicio (estable para URLs)
        s['session_id'] = s['start'].strftime('%Y%m%dT%H%M%S')
        s['duration_min'] = round((s['end'] - s['start']).total_seconds() / 60, 1)
        s['bb_per_100'] = round(s['net_bb'] / s['hands'] * 100, 1) if s['hands'] > 0 else 0
        s['net_bb'] = round(s['net_bb'], 1)
        s['net_usd'] = round(s['net_usd'], 2)
        s['start_str'] = s['start'].strftime('%H:%M')
        s['end_str'] = s['end'].strftime('%H:%M')
        s['start_iso'] = s['start'].isoformat()
        # Label legible para mostrar al usuario
        s['label'] = f"{s['date_label']} {s['start_str']}-{s['end_str']}"
        del s['start'], s['end']
        if not include_hand_ids:
            del s['hand_ids']

    # Guardar en cache de request
    if g is not None:
        setattr(g, cache_key, sessions)

    return sessions


def get_session_hand_ids(session_id: str) -> List[str]:
    """Devuelve los hand_ids de una sesión específica por su session_id.

    session_id formato: YYYYMMDDTHHMMSS (del campo session_id en by_session).
    """
    all_sessions = by_session(include_hand_ids=True)
    for s in all_sessions:
        if s['session_id'] == session_id:
            return s['hand_ids']
    return []
