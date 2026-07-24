"""
Capa de persistencia SQLite.
Permite acumular manos a lo largo del tiempo sin re-parsear.
"""

import sqlite3
import json
import os
from typing import List, Optional
from datetime import datetime
from core.models import Hand, Action, PlayerSeat, Card

CALL_EV_MODEL_VERSION = 'pedagogical_weighted_range_v2'

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'hands.db')


def get_db_path():
    return os.environ.get('POKER_DB_PATH', DB_PATH)


def init_db():
    """Crea las tablas si no existen."""
    db_path = get_db_path()
    os.makedirs(os.path.dirname(db_path), exist_ok=True)

    with sqlite3.connect(db_path) as conn:
        # 1) Crear tablas (sin índices nuevos todavía)
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS hands (
            hand_id TEXT PRIMARY KEY,
            site TEXT,
            datetime TEXT,
            sb REAL,
            bb REAL,
            table_name TEXT,
            max_players INTEGER,
            btn_seat INTEGER,
            hero TEXT,
            hero_cards TEXT,
            hero_position TEXT,
            hero_hand_label TEXT,
            flop TEXT,
            turn TEXT,
            river TEXT,
            pot REAL,
            rake REAL,
            hero_net REAL,
            hero_invested REAL,
            data_json TEXT,
            allin_ev_adjustment REAL DEFAULT NULL,
            has_allin_showdown INTEGER DEFAULT 0,
            raw_text TEXT DEFAULT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_hero_pos ON hands(hero_position);
        CREATE INDEX IF NOT EXISTS idx_datetime ON hands(datetime);
        CREATE INDEX IF NOT EXISTS idx_hero_hand_label ON hands(hero_hand_label);

        CREATE TABLE IF NOT EXISTS postflop_decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hand_id TEXT,
            street TEXT,
            action_index INTEGER,
            line_type TEXT,
            hero_in_position INTEGER,
            hero_was_aggressor INTEGER,
            hero_role TEXT,
            actual_action TEXT,
            facing_action TEXT,
            facing_size REAL,
            bet_size REAL,
            size_pct REAL,
            pot_before REAL,
            board_category TEXT,
            board_description TEXT,
            range_adv_favors TEXT,
            hand_tier TEXT,
            equity REAL,
            villain_range_size INTEGER,
            severity TEXT,
            matches_concept INTEGER,
            concept_tags TEXT,
            concept_evaluation TEXT,
            suggestion TEXT,
            data_json TEXT,
            fe_required REAL,
            fe_realized INTEGER,
            fe_required_raw REAL DEFAULT NULL,
            fe_ev_if_called REAL DEFAULT NULL,
            fe_ev_realized REAL DEFAULT NULL,
            fe_multiway_players INTEGER DEFAULT 0,
            fe_model TEXT DEFAULT NULL,
            range_profile TEXT DEFAULT NULL,
            ev_model TEXT DEFAULT NULL,
            FOREIGN KEY(hand_id) REFERENCES hands(hand_id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_decisions_hand ON postflop_decisions(hand_id);
        CREATE INDEX IF NOT EXISTS idx_decisions_severity ON postflop_decisions(severity);
        CREATE INDEX IF NOT EXISTS idx_decisions_street ON postflop_decisions(street);
        CREATE INDEX IF NOT EXISTS idx_decisions_line ON postflop_decisions(line_type);

        CREATE TABLE IF NOT EXISTS preflop_decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hand_id TEXT UNIQUE,
            situation_type TEXT,
            hero_pos TEXT,
            opener_pos TEXT,
            threebettor_pos TEXT,
            hero_hand TEXT,
            actual_action TEXT,
            recommended_action TEXT,
            recommended_label TEXT,
            explanation TEXT,
            matches_gto INTEGER,
            FOREIGN KEY(hand_id) REFERENCES hands(hand_id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_preflop_hand ON preflop_decisions(hand_id);
        CREATE INDEX IF NOT EXISTS idx_preflop_match ON preflop_decisions(matches_gto);

        CREATE TABLE IF NOT EXISTS call_ev_cache (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hand_id TEXT,
            street TEXT,
            hero_cards TEXT,
            villain_cards TEXT,
            villain_name TEXT,
            villain_showed INTEGER,
            board TEXT,
            pot_before_call REAL,
            call_amount REAL,
            equity REAL,
            pot_odds_needed REAL,
            ev_call REAL,
            verdict TEXT,
            range_size INTEGER,
            actual_won INTEGER,
            luck TEXT,
            range_profile TEXT DEFAULT NULL,
            ev_model TEXT DEFAULT NULL,
            confidence_score REAL DEFAULT NULL,
            confidence_label TEXT DEFAULT NULL,
            FOREIGN KEY(hand_id) REFERENCES hands(hand_id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_callev_hand ON call_ev_cache(hand_id);
        CREATE INDEX IF NOT EXISTS idx_callev_verdict ON call_ev_cache(verdict);
        CREATE INDEX IF NOT EXISTS idx_callev_street ON call_ev_cache(street);

        CREATE TABLE IF NOT EXISTS call_ev_processed (
            hand_id TEXT PRIMARY KEY,
            model_version TEXT DEFAULT NULL,
            FOREIGN KEY(hand_id) REFERENCES hands(hand_id) ON DELETE CASCADE
        );
        """)

        # 2) Migración: agregar columnas a DBs existentes si faltan
        existing_cols = {row[1] for row in conn.execute("PRAGMA table_info(hands)").fetchall()}
        if 'allin_ev_adjustment' not in existing_cols:
            conn.execute("ALTER TABLE hands ADD COLUMN allin_ev_adjustment REAL DEFAULT NULL")
        if 'has_allin_showdown' not in existing_cols:
            conn.execute("ALTER TABLE hands ADD COLUMN has_allin_showdown INTEGER DEFAULT 0")
        if 'raw_text' not in existing_cols:
            conn.execute("ALTER TABLE hands ADD COLUMN raw_text TEXT DEFAULT NULL")

        # Migración: FE columns en postflop_decisions
        existing_post_cols = {row[1] for row in conn.execute("PRAGMA table_info(postflop_decisions)").fetchall()}
        if 'fe_required' not in existing_post_cols:
            conn.execute("ALTER TABLE postflop_decisions ADD COLUMN fe_required REAL DEFAULT NULL")
        if 'fe_realized' not in existing_post_cols:
            conn.execute("ALTER TABLE postflop_decisions ADD COLUMN fe_realized INTEGER DEFAULT NULL")
        if 'fe_required_raw' not in existing_post_cols:
            conn.execute("ALTER TABLE postflop_decisions ADD COLUMN fe_required_raw REAL DEFAULT NULL")
        if 'fe_ev_if_called' not in existing_post_cols:
            conn.execute("ALTER TABLE postflop_decisions ADD COLUMN fe_ev_if_called REAL DEFAULT NULL")
        if 'fe_ev_realized' not in existing_post_cols:
            conn.execute("ALTER TABLE postflop_decisions ADD COLUMN fe_ev_realized REAL DEFAULT NULL")
        if 'fe_multiway_players' not in existing_post_cols:
            conn.execute("ALTER TABLE postflop_decisions ADD COLUMN fe_multiway_players INTEGER DEFAULT 0")
        if 'fe_model' not in existing_post_cols:
            conn.execute("ALTER TABLE postflop_decisions ADD COLUMN fe_model TEXT DEFAULT NULL")
        if 'range_profile' not in existing_post_cols:
            conn.execute("ALTER TABLE postflop_decisions ADD COLUMN range_profile TEXT DEFAULT NULL")
        if 'ev_model' not in existing_post_cols:
            conn.execute("ALTER TABLE postflop_decisions ADD COLUMN ev_model TEXT DEFAULT NULL")

        existing_call_cols = {row[1] for row in conn.execute("PRAGMA table_info(call_ev_cache)").fetchall()}
        if 'range_profile' not in existing_call_cols:
            conn.execute("ALTER TABLE call_ev_cache ADD COLUMN range_profile TEXT DEFAULT NULL")
        if 'ev_model' not in existing_call_cols:
            conn.execute("ALTER TABLE call_ev_cache ADD COLUMN ev_model TEXT DEFAULT NULL")
        if 'confidence_score' not in existing_call_cols:
            conn.execute("ALTER TABLE call_ev_cache ADD COLUMN confidence_score REAL DEFAULT NULL")
        if 'confidence_label' not in existing_call_cols:
            conn.execute("ALTER TABLE call_ev_cache ADD COLUMN confidence_label TEXT DEFAULT NULL")

        existing_call_proc_cols = {row[1] for row in conn.execute("PRAGMA table_info(call_ev_processed)").fetchall()}
        if 'model_version' not in existing_call_proc_cols:
            conn.execute("ALTER TABLE call_ev_processed ADD COLUMN model_version TEXT DEFAULT NULL")

        # 3) Crear índices que dependen de columnas potencialmente recién agregadas
        conn.execute("CREATE INDEX IF NOT EXISTS idx_bb ON hands(bb)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_allin ON hands(has_allin_showdown)")

        conn.commit()


def _serialize_cards(cards) -> str:
    if not cards:
        return ''
    if isinstance(cards, list):
        return ' '.join(str(c) for c in cards)
    return str(cards)


def save_hand(hand: Hand, precompute_call_ev: bool = True):
    """Guarda una mano. Idempotente: si ya existe, la reemplaza.
    También precomputa y guarda el EV adjustment de all-ins para acelerar stats."""
    db_path = get_db_path()

    hero_pos = hand.hero_position()
    hero_label = hand.hero_hand_label()

    data = {
        'seats': [{'seat': s.seat, 'player': s.player, 'stack': s.stack,
                   'position': s.position, 'cards': _serialize_cards(s.cards) if s.cards else None}
                  for s in hand.seats],
        'preflop_actions': [_action_dict(a) for a in hand.preflop_actions],
        'flop_actions': [_action_dict(a) for a in hand.flop_actions],
        'turn_actions': [_action_dict(a) for a in hand.turn_actions],
        'river_actions': [_action_dict(a) for a in hand.river_actions],
        'shows': {p: _serialize_cards(c) for p, c in hand.shows.items()},
        'collected': hand.collected,
    }

    # Precomputar all-in EV adjustment (caro pero one-time)
    allin_ev_adj = None
    has_allin = 0
    try:
        from analysis.allin_ev import calculate_allin_ev
        result = calculate_allin_ev(hand)
        if result:
            allin_ev_adj = result['ev_adjustment']
            has_allin = 1
    except Exception:
        pass

    # Precomputar call EV vs rango (más caro, solo para manos con flop)
    call_ev_results = None
    if precompute_call_ev and hand.flop:
        try:
            from analysis.call_ev import analyze_call_ev
            call_ev_results = analyze_call_ev(hand)
        except Exception:
            call_ev_results = []

    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            INSERT OR REPLACE INTO hands
            (hand_id, site, datetime, sb, bb, table_name, max_players, btn_seat,
             hero, hero_cards, hero_position, hero_hand_label,
             flop, turn, river, pot, rake, hero_net, hero_invested, data_json,
             allin_ev_adjustment, has_allin_showdown, raw_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            hand.hand_id, hand.site,
            hand.datetime.isoformat() if hand.datetime else None,
            hand.sb, hand.bb, hand.table, hand.max_players, hand.btn_seat,
            hand.hero, _serialize_cards(hand.hero_cards),
            hero_pos, hero_label,
            _serialize_cards(hand.flop),
            str(hand.turn) if hand.turn else '',
            str(hand.river) if hand.river else '',
            hand.pot, hand.rake, hand.hero_net, hand.hero_invested,
            json.dumps(data),
            allin_ev_adj, has_allin,
            hand.raw_text,
        ))
        # Guardar call_ev en la misma transacción
        if call_ev_results is not None:
            save_call_ev_results(hand.hand_id, call_ev_results, conn=conn)
        conn.commit()


def backfill_allin_ev():
    """Recalcula y guarda allin_ev_adjustment para manos que no lo tengan.
    Se ejecuta una sola vez al migrar DB vieja a nueva versión."""
    from analysis.allin_ev import calculate_allin_ev
    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        # Manos sin EV calculado + manos sospechosas marcadas en 0 por parsers viejos
        # (ej: straddle all-in preflop que antes no se detectaba).
        rows = conn.execute("""
            SELECT * FROM hands
            WHERE
                (allin_ev_adjustment IS NULL AND has_allin_showdown = 0)
                OR
                (
                    allin_ev_adjustment = 0
                    AND has_allin_showdown = 0
                    AND raw_text IS NOT NULL
                    AND (
                        LOWER(raw_text) LIKE '%all-in%'
                        OR LOWER(raw_text) LIKE '%all in%'
                    )
                )
        """).fetchall()
        if not rows:
            return 0

        updated = 0
        for r in rows:
            try:
                hand = _row_to_hand(r)
                result = calculate_allin_ev(hand)
                if result:
                    conn.execute("""
                        UPDATE hands SET allin_ev_adjustment = ?, has_allin_showdown = 1
                        WHERE hand_id = ?
                    """, (result['ev_adjustment'], r['hand_id']))
                else:
                    # Marcar como procesada sin all-in (adjustment = 0 distingue de NULL)
                    conn.execute("""
                        UPDATE hands SET allin_ev_adjustment = 0, has_allin_showdown = 0
                        WHERE hand_id = ?
                    """, (r['hand_id'],))
                updated += 1
            except Exception:
                pass
        conn.commit()
        return updated


def repair_straddle_allin_parsing(batch_size: int = None) -> int:
    """Repara manos históricas parseadas antes del soporte de straddle all-in.

    Busca manos con raw_text que contiene straddle/all-in, pero cuyo data_json no
    tiene ninguna acción marcada allin. Reparsea desde raw_text y vuelve a guardar.
    """
    from parsing.gg_parser import parse_hand

    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        sql = """
            SELECT hand_id, data_json, raw_text
            FROM hands
            WHERE raw_text IS NOT NULL
              AND LOWER(raw_text) LIKE '%straddle%'
              AND (LOWER(raw_text) LIKE '%all-in%' OR LOWER(raw_text) LIKE '%all in%')
        """
        if batch_size:
            sql += f" LIMIT {int(batch_size)}"
        rows = conn.execute(sql).fetchall()
        if not rows:
            return 0

    repaired = 0
    for r in rows:
        try:
            data = json.loads(r['data_json']) if r['data_json'] else {}
            has_allin_flag = False
            for key in ('preflop_actions', 'flop_actions', 'turn_actions', 'river_actions'):
                for a in data.get(key, []):
                    if a.get('allin'):
                        has_allin_flag = True
                        break
                if has_allin_flag:
                    break
            if has_allin_flag:
                continue

            hand = parse_hand(r['raw_text'])
            if not hand:
                continue
            save_hand(hand)
            repaired += 1
        except Exception:
            continue

    return repaired


def _action_dict(a: Action) -> dict:
    return {
        'player': a.player, 'action': a.action,
        'amount': a.amount, 'total': a.total,
        'allin': a.allin, 'street': a.street
    }


def load_hand(hand_id: str) -> Optional[Hand]:
    """Reconstruye un Hand desde la DB."""
    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM hands WHERE hand_id = ?", (hand_id,)).fetchone()
        if not row:
            return None
        return _row_to_hand(row)


def _row_to_hand(row) -> Hand:
    data = json.loads(row['data_json']) if row['data_json'] else {}

    seats = []
    for s in data.get('seats', []):
        cards = None
        if s.get('cards'):
            try:
                cards = [Card.from_str(c) for c in s['cards'].split()]
            except Exception:
                cards = None
        seats.append(PlayerSeat(
            seat=s['seat'], player=s['player'], stack=s['stack'],
            position=s.get('position'), cards=cards
        ))

    def parse_actions(lst):
        return [Action(**a) for a in lst]

    hand = Hand(
        hand_id=row['hand_id'],
        site=row['site'],
        datetime=datetime.fromisoformat(row['datetime']) if row['datetime'] else None,
        sb=row['sb'], bb=row['bb'],
        table=row['table_name'] or '',
        max_players=row['max_players'] or 6,
        btn_seat=row['btn_seat'] or 0,
        hero=row['hero'],
        hero_cards=[Card.from_str(c) for c in (row['hero_cards'] or '').split() if c],
        seats=seats,
        preflop_actions=parse_actions(data.get('preflop_actions', [])),
        flop_actions=parse_actions(data.get('flop_actions', [])),
        turn_actions=parse_actions(data.get('turn_actions', [])),
        river_actions=parse_actions(data.get('river_actions', [])),
        flop=[Card.from_str(c) for c in (row['flop'] or '').split() if c] or None,
        turn=Card.from_str(row['turn']) if row['turn'] else None,
        river=Card.from_str(row['river']) if row['river'] else None,
        pot=row['pot'] or 0,
        rake=row['rake'] or 0,
        hero_net=row['hero_net'] or 0,
        hero_invested=row['hero_invested'] or 0,
        shows={p: [Card.from_str(c) for c in s.split() if c]
               for p, s in data.get('shows', {}).items()},
        collected=data.get('collected', {}),
    )
    return hand


def all_hands() -> List[Hand]:
    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM hands ORDER BY datetime ASC").fetchall()
        return [_row_to_hand(r) for r in rows]


def all_hands_filtered(stake: float = None, filter_hand_ids: list = None) -> List[Hand]:
    """Versión filtrada de all_hands. Carga solo las manos que matchean los filtros.
    Usar esta cuando se va a filtrar después en Python — evita cargar/parsear manos
    que no se van a usar."""
    db_path = get_db_path()
    where_clauses = []
    params = []
    if stake is not None:
        where_clauses.append("bb = ?")
        params.append(stake)
    if filter_hand_ids is not None:
        if not filter_hand_ids:
            return []
        placeholders = ','.join('?' * len(filter_hand_ids))
        where_clauses.append(f"hand_id IN ({placeholders})")
        params.extend(filter_hand_ids)
    where_sql = (" WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            f"SELECT * FROM hands{where_sql} ORDER BY datetime ASC", tuple(params)
        ).fetchall()
        return [_row_to_hand(r) for r in rows]


def hand_count() -> int:
    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        return conn.execute("SELECT COUNT(*) FROM hands").fetchone()[0]


def hand_exists(hand_id: str) -> bool:
    """Devuelve True si la mano ya existe en la DB."""
    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT 1 FROM hands WHERE hand_id = ? LIMIT 1", (hand_id,)).fetchone()
        return row is not None


def existing_hand_ids(hand_ids: List[str]) -> set:
    """Devuelve el subconjunto de hand_ids que ya existen en DB."""
    if not hand_ids:
        return set()
    db_path = get_db_path()
    existing = set()
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        chunk_size = 900
        for i in range(0, len(hand_ids), chunk_size):
            chunk = hand_ids[i:i + chunk_size]
            placeholders = ','.join('?' * len(chunk))
            rows = conn.execute(
                f"SELECT hand_id FROM hands WHERE hand_id IN ({placeholders})",
                tuple(chunk),
            ).fetchall()
            existing.update(r['hand_id'] for r in rows)
    return existing


def save_deep_decision(hand_id: str, d):
    """Guarda una decisión profunda postflop (de analyze_hand_deep)."""
    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        line = d.line
        tex = d.board_texture
        # FE
        fe_req = getattr(d, 'fe_required', None)
        fe_real = getattr(d, 'fe_realized', None)
        fe_real_int = None if fe_real is None else (1 if fe_real else 0)
        conn.execute("""
            INSERT INTO postflop_decisions
            (hand_id, street, action_index, line_type,
             hero_in_position, hero_was_aggressor, hero_role,
             actual_action, facing_action, facing_size, bet_size, size_pct, pot_before,
             board_category, board_description, range_adv_favors,
             hand_tier, equity, villain_range_size,
             severity, matches_concept,
             concept_tags, concept_evaluation, suggestion, data_json,
             fe_required, fe_realized, fe_required_raw, fe_ev_if_called,
             fe_ev_realized, fe_multiway_players, fe_model, range_profile, ev_model)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            hand_id, line.street, line.action_index, line.line_type,
            int(line.in_position), int(line.hero_role == 'aggressor'), line.hero_role,
            line.hero_action, line.facing, line.facing_size, line.bet_size,
            line.size_pct, line.pot_before,
            tex.category if tex else '',
            tex.describe() if tex else '',
            '',
            d.hand_strength.tier if d.hand_strength else '',
            d.equity, d.villain_range_size,
            d.severity, int(d.severity == 'ok'),
            ','.join(d.concept_tags),
            d.evaluation, d.suggestion,
            json.dumps({
                'line_type': line.line_type,
                'ev_model': getattr(d, 'ev_model', 'pedagogical'),
                'range_profile': getattr(d, 'range_profile', ''),
            }),
            fe_req, fe_real_int,
            getattr(d, 'fe_required_raw', None),
            getattr(d, 'fe_ev_if_called', None),
            getattr(d, 'fe_ev_realized', None),
            getattr(d, 'fe_multiway_players', 0),
            getattr(d, 'fe_model', ''),
            getattr(d, 'range_profile', ''),
            getattr(d, 'ev_model', 'pedagogical'),
        ))
        conn.commit()


def clear_postflop_for_hand(hand_id: str):
    """Borra todas las decisiones postflop de una mano (antes de reanalizar)."""
    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        conn.execute("DELETE FROM postflop_decisions WHERE hand_id = ?", (hand_id,))
        conn.commit()


def save_postflop_decision(hand_id: str, decision):
    """LEGACY: mantenido por compatibilidad."""
    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        conn.execute("DELETE FROM postflop_decisions WHERE hand_id = ? AND street = ?",
                     (hand_id, decision.street))
        conn.execute("""
            INSERT INTO postflop_decisions
            (hand_id, street, hero_in_position, hero_was_aggressor,
             actual_action, facing_action, board_category,
             hand_tier, severity, matches_concept,
             concept_tags, concept_evaluation, suggestion, data_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            hand_id, decision.street,
            int(decision.hero_in_position), int(decision.hero_was_aggressor),
            decision.actual_action, decision.facing_action,
            decision.board_category,
            decision.hero_hand_strength.tier if decision.hero_hand_strength else '',
            decision.severity, int(decision.matches_concept),
            ','.join(decision.concept_tags),
            decision.concept_evaluation, decision.suggestion,
            json.dumps({}),
        ))
        conn.commit()


def save_preflop_decision(hand_id: str, analysis: dict):
    """Guarda análisis preflop con etiqueta VALUE/BLUFF/MIXED y explicación."""
    db_path = get_db_path()
    sit = analysis['situation']
    rec = analysis['recommendation']
    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            INSERT OR REPLACE INTO preflop_decisions
            (hand_id, situation_type, hero_pos, opener_pos, threebettor_pos, hero_hand,
             actual_action, recommended_action, recommended_label, explanation, matches_gto)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            hand_id, sit.get('type'), sit.get('hero_pos'),
            sit.get('opener_pos') or sit.get('threebetter_pos') or sit.get('fourbetter_pos'),
            sit.get('threebetter_pos'),
            sit.get('hero_hand'),
            analysis['actual'],
            rec.get('action', ''),
            rec.get('role', ''),
            rec.get('explanation', ''),
            int(analysis['match']),
        ))
        conn.commit()


def query(sql: str, params: tuple = ()) -> List[dict]:
    """Helper para queries arbitrarias."""
    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def clear_all():
    """Borra todo. Usar con cuidado."""
    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        conn.execute("DELETE FROM postflop_decisions")
        conn.execute("DELETE FROM preflop_decisions")
        conn.execute("DELETE FROM call_ev_cache")
        conn.execute("DELETE FROM call_ev_processed")
        conn.execute("DELETE FROM hands")
        conn.commit()


def save_call_ev_results(hand_id: str, calls: list, conn=None):
    """Guarda los resultados de analyze_call_ev en la tabla cache.
    Si conn se pasa, usa esa conexión (no commitea). Si no, crea una nueva."""
    own_conn = conn is None
    if own_conn:
        conn = sqlite3.connect(get_db_path())
    try:
        # Borrar entries previas de esta mano (idempotente)
        conn.execute("DELETE FROM call_ev_cache WHERE hand_id = ?", (hand_id,))
        for c in calls:
            # Serializar cartas/board
            hero_cards = _serialize_cards(c.get('hero_cards'))
            villain_cards = _serialize_cards(c.get('villain_cards')) if c.get('villain_cards') else None
            board = _serialize_cards(c.get('board'))
            conn.execute("""
                INSERT INTO call_ev_cache
                (hand_id, street, hero_cards, villain_cards, villain_name, villain_showed,
                 board, pot_before_call, call_amount, equity, pot_odds_needed, ev_call,
                 verdict, range_size, actual_won, luck, range_profile, ev_model,
                 confidence_score, confidence_label)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                hand_id, c.get('street'), hero_cards, villain_cards,
                c.get('villain_name'), 1 if c.get('villain_showed') else 0,
                board, c.get('pot_before_call'), c.get('call_amount'),
                c.get('equity'), c.get('pot_odds_needed'), c.get('ev_call'),
                c.get('verdict'), c.get('range_size'),
                1 if c.get('actual_won') else 0, c.get('luck'),
                c.get('range_profile'), c.get('ev_model'),
                c.get('confidence_score'), c.get('confidence_label'),
            ))
        # Marcar como procesada (aunque calls esté vacío, ya la analizamos)
        conn.execute(
            "INSERT OR REPLACE INTO call_ev_processed (hand_id, model_version) VALUES (?, ?)",
            (hand_id, CALL_EV_MODEL_VERSION),
        )
        if own_conn:
            conn.commit()
    finally:
        if own_conn:
            conn.close()


def backfill_call_ev(batch_size: int = None):
    """Procesa las manos que no tienen análisis de call_ev cacheado.

    Args:
      batch_size: si se pasa, procesa solo ese máximo de manos por llamada
                  (para no bloquear). None = procesa todas.
    """
    from analysis.call_ev import analyze_call_ev
    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        sql = """
            SELECT h.* FROM hands h
            LEFT JOIN call_ev_processed p ON h.hand_id = p.hand_id
            WHERE (p.hand_id IS NULL OR p.model_version IS NULL OR p.model_version != ?)
              AND h.flop IS NOT NULL AND h.flop != ''
        """
        params = (CALL_EV_MODEL_VERSION,)
        if batch_size:
            sql += f" LIMIT {int(batch_size)}"
        rows = conn.execute(sql, params).fetchall()
        if not rows:
            return 0

        processed = 0
        for r in rows:
            try:
                hand = _row_to_hand(r)
                calls = analyze_call_ev(hand)
                save_call_ev_results(r['hand_id'], calls, conn=conn)
                processed += 1
            except Exception:
                try:
                    conn.execute(
                        "INSERT OR REPLACE INTO call_ev_processed (hand_id, model_version) VALUES (?, ?)",
                        (r['hand_id'], CALL_EV_MODEL_VERSION)
                    )
                except Exception:
                    pass
        conn.commit()
        return processed


def count_pending_call_ev() -> int:
    """Cuántas manos faltan procesar para call-EV."""
    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("""
            SELECT COUNT(*) FROM hands h
            LEFT JOIN call_ev_processed p ON h.hand_id = p.hand_id
            WHERE (p.hand_id IS NULL OR p.model_version IS NULL OR p.model_version != ?)
              AND h.flop IS NOT NULL AND h.flop != ''
        """, (CALL_EV_MODEL_VERSION,)).fetchone()
        return row[0] if row else 0


def backfill_fold_equity(batch_size: int = None) -> int:
    """Backfill FE using the current model (multiway + equity when called)."""
    from analysis.fold_equity import calculate_fold_equity
    from analysis.lines import detect_hero_lines

    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        sql = """
            SELECT d.id, d.hand_id, d.street, d.action_index, d.equity,
                   d.actual_action, d.bet_size, d.pot_before
            FROM postflop_decisions d
            WHERE d.actual_action IN ('bets', 'raises')
              AND d.bet_size > 0 AND d.pot_before > 0
              AND (
                   d.fe_model IS NULL
                OR d.fe_required_raw IS NULL
                OR d.fe_ev_if_called IS NULL
              )
        """
        if batch_size:
            sql += f" LIMIT {int(batch_size)}"
        rows = conn.execute(sql).fetchall()
        if not rows:
            return 0

        hand_cache = {}
        lines_cache = {}
        updated = 0

        for r in rows:
            hand_id = r['hand_id']
            if hand_id not in hand_cache:
                hand_obj = load_hand(hand_id)
                hand_cache[hand_id] = hand_obj
                if hand_obj:
                    line_map = {(ln.street, ln.action_index): ln for ln in detect_hero_lines(hand_obj)}
                else:
                    line_map = {}
                lines_cache[hand_id] = line_map

            hand_obj = hand_cache.get(hand_id)
            line_obj = lines_cache.get(hand_id, {}).get((r['street'], r['action_index']))

            fe_data = None
            if hand_obj and line_obj:
                try:
                    fe_data = calculate_fold_equity(hand_obj, line_obj, r['equity'])
                except Exception:
                    fe_data = None

            if not fe_data:
                # Minimal fallback so rows are not left null.
                fe_required = r['bet_size'] / (r['bet_size'] + r['pot_before']) * 100
                fe_data = {
                    'fe_required': round(fe_required, 1),
                    'fe_realized': None,
                    'fe_required_raw': round(fe_required, 1),
                    'fe_ev_if_called': None,
                    'fe_ev_realized': None,
                    'fe_multiway_players': 0,
                    'fe_model': 'legacy_raw',
                }

            fe_real = fe_data.get('fe_realized')
            fe_real_int = None if fe_real is None else (1 if fe_real else 0)

            conn.execute("""
                UPDATE postflop_decisions
                SET fe_required = ?, fe_realized = ?, fe_required_raw = ?,
                    fe_ev_if_called = ?, fe_ev_realized = ?,
                    fe_multiway_players = ?, fe_model = ?
                WHERE id = ?
            """, (
                fe_data.get('fe_required'),
                fe_real_int,
                fe_data.get('fe_required_raw'),
                fe_data.get('fe_ev_if_called'),
                fe_data.get('fe_ev_realized'),
                fe_data.get('fe_multiway_players') or 0,
                fe_data.get('fe_model'),
                r['id'],
            ))
            updated += 1

        conn.commit()
        return updated


def count_pending_fe() -> int:
    """How many aggressive decisions are missing current FE model fields."""
    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("""
            SELECT COUNT(*) FROM postflop_decisions
            WHERE actual_action IN ('bets', 'raises')
              AND bet_size > 0 AND pot_before > 0
              AND (
                   fe_model IS NULL
                OR fe_required_raw IS NULL
                OR fe_ev_if_called IS NULL
              )
        """).fetchone()
        return row[0] if row else 0


def backfill_raw_text(uploads_dir: str = None) -> int:
    """Para manos viejas que no tienen raw_text, intenta recuperarlas de los
    archivos en la carpeta uploads/. Cada archivo es un bundle de hand histories
    crudo de GGPoker.

    Args:
      uploads_dir: ruta a la carpeta de uploads. Si es None, usa la default.

    Returns:
      Cantidad de manos actualizadas.
    """
    import os
    import re

    if uploads_dir is None:
        uploads_dir = os.path.join(os.path.dirname(__file__), '..', 'uploads')

    if not os.path.isdir(uploads_dir):
        return 0

    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        # Manos sin raw_text
        missing = conn.execute(
            "SELECT hand_id FROM hands WHERE raw_text IS NULL"
        ).fetchall()
        if not missing:
            return 0
        missing_ids = {r['hand_id'] for r in missing}

        # Recorrer archivos del directorio y matchear hand IDs
        hand_id_pattern = re.compile(r"Poker Hand #([A-Z0-9]+):")
        updated = 0

        for fname in os.listdir(uploads_dir):
            if not fname.endswith('.txt'):
                continue
            if not missing_ids:
                break  # ya procesamos todas
            try:
                fpath = os.path.join(uploads_dir, fname)
                with open(fpath, 'r', encoding='utf-8', errors='ignore') as f:
                    content = f.read()
            except Exception:
                continue

            # Splitear por bloques (separados por doble salto de línea)
            # Cada bloque empieza con "Poker Hand #XXX:"
            blocks = re.split(r'(?=Poker Hand #)', content)
            for block in blocks:
                m = hand_id_pattern.search(block)
                if not m:
                    continue
                hid = m.group(1)
                if hid in missing_ids:
                    conn.execute(
                        "UPDATE hands SET raw_text = ? WHERE hand_id = ?",
                        (block.strip(), hid)
                    )
                    missing_ids.discard(hid)
                    updated += 1

        conn.commit()
        return updated


def count_pending_raw_text() -> int:
    """Cuántas manos faltan raw_text."""
    db_path = get_db_path()
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM hands WHERE raw_text IS NULL"
        ).fetchone()
        return row[0] if row else 0
