"""
GG Poker Analyzer v2 — Flask app con persistencia SQLite.
"""

from flask import Flask, render_template, request, redirect, url_for, jsonify, abort
from werkzeug.utils import secure_filename
import os
import sys
import threading
import time

# Path setup
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, PROJECT_ROOT)

from analysis.pipeline import process_file
from analysis.patterns import (
    aggregate_stats, gto_compliance_stats, postflop_pattern_analysis,
    pnl_breakdown, detect_global_leaks, _tag_to_label, get_available_stakes
)
from core.advisor import advise
from core.ranges_advanced import RFI, VS_RFI, VS_3BET, VS_4BET, SQUEEZE
from core.models import Hand, normalize_hand
from db import sqlite_store

app = Flask(__name__,
            template_folder=os.path.join(os.path.dirname(__file__), 'templates'),
            static_folder=os.path.join(os.path.dirname(__file__), 'static'))
app.config['UPLOAD_FOLDER'] = os.path.join(PROJECT_ROOT, 'uploads')
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

_upload_progress = {}
_upload_progress_lock = threading.Lock()


def _mtt_range_for_spot(scenario, hero_pos, opener_pos=None,
                        threebetter_pos=None, fourbetter_pos=None):
    """Return the simple MTT 100bb PDF range for a helper spot."""
    from core import ranges_mtt

    if scenario == 'rfi':
        return ranges_mtt.RFI.get(hero_pos)
    if scenario == 'facing_open':
        return ranges_mtt.VS_RFI.get(f'{hero_pos}_vs_{opener_pos}')
    if scenario == 'facing_3bet':
        return ranges_mtt.VS_3BET.get(f'{hero_pos}_vs_{threebetter_pos}')
    if scenario == 'facing_4bet':
        return ranges_mtt.VS_4BET.get(f'{hero_pos}_vs_{fourbetter_pos}')
    return None


def _matrix_from_range(range_dict):
    matrix = {}
    if not range_dict:
        return matrix

    for role, hands in range_dict.items():
        if role.startswith('_'):
            continue
        if isinstance(hands, list):
            for h in hands:
                matrix[h] = {'role': role, 'freq': 100}

    mixed_freq = range_dict.get('mixed_freq', {})
    mixed_actions = range_dict.get('_mixed_actions', {})
    for hand, freq in mixed_freq.items():
        if freq >= 30:
            if hand in mixed_actions:
                primary = mixed_actions[hand]
            else:
                from core.ranges_advanced import _infer_mixed_action
                primary = _infer_mixed_action(hand, range_dict)
            matrix[hand] = {
                'role': 'mixed',
                'freq': freq,
                'primary': primary
            }

    return matrix


def _mtt_role_to_action(role, scenario):
    if role == 'value':
        return 'RAISE'
    if role == 'call':
        return 'CALL'
    if role == '3bet_value':
        return '3-BET'
    if role == '4bet_value':
        return '4-BET'
    if role == '5bet_jam':
        return '5-BET JAM'
    return 'FOLD'


def _mtt_spot_label(scenario, hero_pos, opener_pos=None,
                    threebetter_pos=None, fourbetter_pos=None):
    if scenario == 'rfi':
        return f'open raise desde {hero_pos}'
    if scenario == 'facing_open':
        return f'{hero_pos} vs open de {opener_pos}'
    if scenario == 'facing_3bet':
        return f'{hero_pos} vs 3-bet de {threebetter_pos}'
    if scenario == 'facing_4bet':
        return f'{hero_pos} vs 4-bet de {fourbetter_pos}'
    return scenario


def _mtt_advice(scenario, hero_pos, hero_hand, opener_pos=None,
                threebetter_pos=None, fourbetter_pos=None):
    from core.ranges_advanced import classify_hand_in_range

    range_dict = _mtt_range_for_spot(
        scenario, hero_pos,
        opener_pos=opener_pos,
        threebetter_pos=threebetter_pos,
        fourbetter_pos=fourbetter_pos,
    )
    if not range_dict:
        return {
            'action': 'FOLD',
            'role': 'fold',
            'in_range': False,
            'frequency': 0,
            'is_mixed': False,
            'explanation': 'No hay tabla MTT cargada para este spot. El PDF no trae squeeze; usalo en modo Cash.',
        }

    hand = normalize_hand(hero_hand)
    info = classify_hand_in_range(hand, range_dict)
    role = info.get('role', 'fold')
    action = _mtt_role_to_action(role, scenario) if info.get('in_range') else 'FOLD'
    spot = _mtt_spot_label(
        scenario, hero_pos,
        opener_pos=opener_pos,
        threebetter_pos=threebetter_pos,
        fourbetter_pos=fourbetter_pos,
    )
    if info.get('in_range'):
        explanation = (
            f'Modo MTT 100bb simple: {hand} entra como {action} en {spot}. '
            'Base del PDF MTT; LJ se muestra como UTG y HJ como MP.'
        )
    else:
        explanation = (
            f'Modo MTT 100bb simple: {hand} queda fuera del rango de {spot}, '
            'por lo que la accion recomendada es FOLD.'
        )
    return {
        'action': action,
        'role': role if info.get('in_range') else 'fold',
        'in_range': bool(info.get('in_range')),
        'frequency': info.get('frequency', 0),
        'is_mixed': False,
        'explanation': explanation,
    }


def _set_upload_progress(job_id, **updates):
    if not job_id:
        return
    with _upload_progress_lock:
        now = time.time()
        stale = [jid for jid, data in _upload_progress.items()
                 if now - data.get('updated_at', now) > 3600]
        for jid in stale:
            _upload_progress.pop(jid, None)
        current = _upload_progress.setdefault(job_id, {
            'status': 'starting',
            'files_total': 0,
            'files_done': 0,
            'current_file': '',
            'hands_total': 0,
            'hands_done': 0,
            'preflop_decisions': 0,
            'postflop_decisions': 0,
            'errors': [],
            'started_at': now,
        })
        current.update(updates)
        current['updated_at'] = now


@app.after_request
def no_cache(response):
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


@app.context_processor
def inject_active_filters():
    """Inyecta los filtros activos (session, stake) en todos los templates,
    para que el nav superior pueda preservarlos entre páginas."""
    return {
        'nav_session': request.args.get('session', '').strip() or None,
        'nav_stake': request.args.get('stake', '').strip() or None,
    }


def _parse_stake_param():
    """Lee ?stake=NN de la URL. Devuelve None (todos) o float (filtro)."""
    raw = request.args.get('stake', '').strip()
    if not raw or raw.lower() in ('all', 'todos', ''):
        return None
    try:
        return float(raw)
    except (ValueError, TypeError):
        return None


def _parse_session_param():
    """Lee ?session=ID de la URL. Devuelve None (todas) o el session_id string."""
    raw = request.args.get('session', '').strip()
    if not raw or raw.lower() in ('all', 'todas', ''):
        return None
    return raw


_backfill_done = False
_backfill_fe_done = False
_backfill_raw_text_done = False

def _maybe_backfill_evs():
    """Procesa all-in EV para manos viejas que no lo tengan precomputado.
    Solo corre una vez por proceso. Se ejecuta lazy al primer load del dashboard."""
    global _backfill_done
    if _backfill_done:
        return
    try:
        updated = sqlite_store.backfill_allin_ev()
        if updated:
            print(f"[backfill] Procesadas {updated} manos para cachear all-in EV")
    except Exception as e:
        print(f"[backfill] Error: {e}")
    _backfill_done = True


def _maybe_backfill_fe():
    """Calcula FE para decisiones postflop existentes sin FE.
    Es rápido (solo SQL + JSON parse, no recalcula equity)."""
    global _backfill_fe_done
    if _backfill_fe_done:
        return
    try:
        import time
        t0 = time.time()
        updated = sqlite_store.backfill_fold_equity()
        if updated:
            elapsed = time.time() - t0
            print(f"[backfill] FE: {updated} decisiones en {elapsed:.1f}s")
    except Exception as e:
        print(f"[backfill] Error FE: {e}")
    _backfill_fe_done = True


def _maybe_backfill_raw_text():
    """Recupera raw_text de las manos viejas leyendo los archivos de uploads/.
    Rápido (<1seg para miles de manos), one-time."""
    global _backfill_raw_text_done
    if _backfill_raw_text_done:
        return
    try:
        import time
        t0 = time.time()
        updated = sqlite_store.backfill_raw_text(
            uploads_dir=app.config.get('UPLOAD_FOLDER')
        )
        if updated:
            elapsed = time.time() - t0
            print(f"[backfill] Raw text: {updated} manos en {elapsed:.1f}s")
    except Exception as e:
        print(f"[backfill] Error raw_text: {e}")
    _backfill_raw_text_done = True


def _maybe_backfill_call_ev(batch_size: int = 200):
    """Procesa call-EV vs rango incrementalmente.
    Cada llamada procesa hasta `batch_size` manos (~5-10 segundos).
    Devuelve (procesadas, restantes)."""
    try:
        import time
        t0 = time.time()
        updated = sqlite_store.backfill_call_ev(batch_size=batch_size)
        if updated:
            elapsed = time.time() - t0
            print(f"[backfill] Call-EV: {updated} manos en {elapsed:.1f}s")
        remaining = sqlite_store.count_pending_call_ev()
        return updated, remaining
    except Exception as e:
        print(f"[backfill] Error call-ev: {e}")
        return 0, 0


@app.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        return upload()

    sqlite_store.init_db()
    n = sqlite_store.hand_count()
    if n == 0:
        return render_template('upload.html')

    # One-time: si hay manos sin EV calculado (DBs viejas), procesarlas
    # Solo el all-in EV (rápido). El call-EV se procesa cuando entren a /showdown_ev
    _maybe_backfill_evs()
    # FE para decisiones postflop existentes (rápido: solo SQL + JSON parse)
    _maybe_backfill_fe()
    # Raw text de hand histories (para descarga GTO Wizard)
    _maybe_backfill_raw_text()

    stake = _parse_stake_param()
    session_id = _parse_session_param()

    # Sesiones disponibles (siempre las mostramos para que pueda filtrar)
    from analysis.winnings_curve import by_session, get_session_hand_ids
    all_sessions = by_session()
    # Las más recientes primero para el dropdown
    all_sessions_sorted = sorted(all_sessions, key=lambda s: s['start_iso'], reverse=True)

    # Si hay filtro de sesión, obtener sus hand_ids
    filter_hand_ids = None
    current_session = None
    if session_id:
        filter_hand_ids = get_session_hand_ids(session_id)
        # Buscar la sesión actual para mostrar su info
        for s in all_sessions_sorted:
            if s['session_id'] == session_id:
                current_session = s
                break

    # Stakes globales (siempre, para mantener los botones consistentes)
    global_stakes = get_available_stakes()
    # Stakes dentro de la sesión actual (para mostrar conteo de la sesión)
    available_stakes = get_available_stakes(filter_hand_ids=filter_hand_ids)

    # Si el stake elegido no está disponible en la sesión, ignorarlo
    if stake is not None and filter_hand_ids is not None and available_stakes:
        if not any(abs(s['bb'] - stake) < 1e-9 for s in available_stakes):
            stake = None

    stats = aggregate_stats(stake=stake, filter_hand_ids=filter_hand_ids)
    gto = gto_compliance_stats(stake=stake, filter_hand_ids=filter_hand_ids)
    post = postflop_pattern_analysis(stake=stake, filter_hand_ids=filter_hand_ids)
    pnl = pnl_breakdown(stake=stake, filter_hand_ids=filter_hand_ids)
    leaks = detect_global_leaks(stats, gto, post)

    # EV stats (all-in EV)
    from analysis.winnings_curve import ev_summary
    ev = ev_summary(stake=stake, filter_hand_ids=filter_hand_ids)

    return render_template('dashboard.html',
                           stats=stats, gto=gto, post=post, pnl=pnl, leaks=leaks, ev=ev,
                           available_stakes=available_stakes,
                           global_stakes=global_stakes,
                           current_stake=stake,
                           all_sessions=all_sessions_sorted, current_session=current_session,
                           current_session_id=session_id)


@app.route('/upload', methods=['GET', 'POST'])
def upload():
    if request.method == 'POST':
        job_id = request.form.get('job_id', '').strip()
        files = request.files.getlist('files')
        total = {'parsed': 0, 'saved': 0, 'preflop_decisions': 0, 'postflop_decisions': 0}
        errors = []
        selected_files = [f for f in files if f.filename]
        _set_upload_progress(
            job_id,
            status='processing',
            files_total=len(selected_files),
            files_done=0,
            current_file='',
            hands_total=0,
            hands_done=0,
            preflop_decisions=0,
            postflop_decisions=0,
            errors=[],
            _last_file_preflop=0,
            _last_file_postflop=0,
        )

        def progress_callback(event):
            with _upload_progress_lock:
                current = dict(_upload_progress.get(job_id, {}))
            if event.get('event') == 'parsed_file':
                _set_upload_progress(
                    job_id,
                    hands_total=current.get('hands_total', 0) + event.get('parsed', 0),
                )
            elif event.get('event') == 'processed_hand':
                stats = event.get('stats', {})
                preflop_delta = stats.get('preflop_decisions', 0) - current.get('_last_file_preflop', 0)
                postflop_delta = stats.get('postflop_decisions', 0) - current.get('_last_file_postflop', 0)
                _set_upload_progress(
                    job_id,
                    hands_done=current.get('hands_done', 0) + 1,
                    preflop_decisions=current.get('preflop_decisions', 0) + max(preflop_delta, 0),
                    postflop_decisions=current.get('postflop_decisions', 0) + max(postflop_delta, 0),
                    _last_file_preflop=stats.get('preflop_decisions', 0),
                    _last_file_postflop=stats.get('postflop_decisions', 0),
                )

        for f in files:
            if not f.filename:
                continue

            fname_lower = f.filename.lower()
            _set_upload_progress(
                job_id,
                current_file=f.filename,
                _last_file_preflop=0,
                _last_file_postflop=0,
            )

            if fname_lower.endswith('.txt'):
                # Archivo .txt directo
                filename = secure_filename(f.filename)
                fpath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                f.save(fpath)
                try:
                    s = process_file(fpath, progress_callback=progress_callback)
                    for k in total:
                        total[k] += s[k]
                    with _upload_progress_lock:
                        files_done = _upload_progress.get(job_id, {}).get('files_done', 0) + 1
                    _set_upload_progress(
                        job_id,
                        files_done=files_done,
                        _last_file_preflop=0,
                        _last_file_postflop=0,
                    )
                except Exception as e:
                    errors.append(f"{filename}: {e}")
                    _set_upload_progress(job_id, errors=list(errors))

            elif fname_lower.endswith('.zip'):
                # Archivo .zip: descomprimir y procesar cada .txt adentro
                import zipfile
                import tempfile

                filename = secure_filename(f.filename)
                zip_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                f.save(zip_path)

                try:
                    with zipfile.ZipFile(zip_path, 'r') as zf:
                        txt_members = [
                            member for member in zf.namelist()
                            if member.lower().endswith('.txt') and not member.startswith('__MACOSX')
                        ]
                        with _upload_progress_lock:
                            files_total = _upload_progress.get(job_id, {}).get('files_total', len(selected_files))
                        _set_upload_progress(job_id, files_total=files_total - 1 + len(txt_members))
                        # Extraer solo .txt
                        for member in txt_members:
                            if True:
                                # Extraer con nombre seguro
                                safe_name = secure_filename(os.path.basename(member))
                                if not safe_name:
                                    continue
                                extract_path = os.path.join(app.config['UPLOAD_FOLDER'], safe_name)
                                _set_upload_progress(
                                    job_id,
                                    current_file=safe_name,
                                    _last_file_preflop=0,
                                    _last_file_postflop=0,
                                )

                                with zf.open(member) as source, open(extract_path, 'wb') as target:
                                    target.write(source.read())

                                # Procesar
                                try:
                                    s = process_file(extract_path, progress_callback=progress_callback)
                                    for k in total:
                                        total[k] += s[k]
                                    with _upload_progress_lock:
                                        files_done = _upload_progress.get(job_id, {}).get('files_done', 0) + 1
                                    _set_upload_progress(
                                        job_id,
                                        files_done=files_done,
                                        _last_file_preflop=0,
                                        _last_file_postflop=0,
                                    )
                                except Exception as e:
                                    errors.append(f"{safe_name}: {e}")
                                    _set_upload_progress(job_id, errors=list(errors))

                except zipfile.BadZipFile:
                    errors.append(f"{filename}: archivo ZIP corrupto")
                    _set_upload_progress(job_id, errors=list(errors))
                except Exception as e:
                    errors.append(f"{filename}: {e}")
                    _set_upload_progress(job_id, errors=list(errors))
                finally:
                    # Borrar el .zip después de procesar
                    try:
                        os.remove(zip_path)
                    except OSError:
                        pass

        _set_upload_progress(
            job_id,
            status='done',
            current_file='',
            hands_total=total['parsed'],
            hands_done=total['saved'],
            preflop_decisions=total['preflop_decisions'],
            postflop_decisions=total['postflop_decisions'],
            errors=errors,
        )
        return redirect(url_for('index'))
    return render_template('upload.html')


@app.route('/upload/progress/<job_id>')
def upload_progress(job_id):
    with _upload_progress_lock:
        data = dict(_upload_progress.get(job_id, {}))
    if not data:
        return jsonify({'status': 'idle'})
    data.pop('_last_file_preflop', None)
    data.pop('_last_file_postflop', None)
    return jsonify(data)


@app.route('/clear', methods=['POST'])
def clear():
    sqlite_store.clear_all()
    # también borrar archivos
    import glob
    for f in glob.glob(os.path.join(app.config['UPLOAD_FOLDER'], '*.txt')):
        os.remove(f)
    return redirect(url_for('index'))


@app.route('/recalculate', methods=['POST'])
def recalculate():
    """Recalcula caches de análisis para aplicar cambios sin reimportar manos."""
    repaired = 0
    allin_updated = 0
    fe_updated = 0
    call_updated = 0
    try:
        repaired = sqlite_store.repair_straddle_allin_parsing() or 0
    except Exception as e:
        print(f"[recalculate] repair error: {e}")
    try:
        allin_updated = sqlite_store.backfill_allin_ev() or 0
    except Exception as e:
        print(f"[recalculate] allin error: {e}")
    try:
        fe_updated = sqlite_store.backfill_fold_equity() or 0
    except Exception as e:
        print(f"[recalculate] fe error: {e}")
    try:
        call_updated = sqlite_store.backfill_call_ev() or 0
    except Exception as e:
        print(f"[recalculate] call-ev error: {e}")

    return redirect(url_for(
        'upload',
        recalc='1',
        repaired=repaired,
        allin=allin_updated,
        fe=fe_updated,
        call=call_updated,
    ))


@app.route('/mistakes')
def mistakes():
    """Errores preflop GTO con análisis avanzado."""
    from analysis.winnings_curve import by_session, get_session_hand_ids
    filter_type = request.args.get('filter', 'mistakes')
    stake = _parse_stake_param()
    session_id = _parse_session_param()

    # Sesiones disponibles
    all_sessions = by_session()
    all_sessions_sorted = sorted(all_sessions, key=lambda s: s['start_iso'], reverse=True)
    current_session = None
    session_hand_ids = None
    if session_id:
        session_hand_ids = get_session_hand_ids(session_id)
        for s in all_sessions_sorted:
            if s['session_id'] == session_id:
                current_session = s
                break

    global_stakes = get_available_stakes()
    available_stakes = get_available_stakes(filter_hand_ids=session_hand_ids)
    if stake is not None and session_hand_ids is not None and available_stakes:
        if not any(abs(s['bb'] - stake) < 1e-9 for s in available_stakes):
            stake = None

    where_clauses = []
    params = []

    if filter_type == 'mistakes':
        where_clauses.append("p.matches_gto = 0")
    elif filter_type == 'value':
        where_clauses.append("(p.recommended_label LIKE '%value%' OR p.recommended_label = 'value')")
    elif filter_type == 'bluff':
        where_clauses.append("(p.recommended_label LIKE '%bluff%' OR p.recommended_label = 'bluff')")

    if stake is not None:
        where_clauses.append("h.bb = ?")
        params.append(stake)
    if session_hand_ids is not None:
        if not session_hand_ids:
            where_clauses.append("1 = 0")
        else:
            placeholders = ','.join('?' * len(session_hand_ids))
            where_clauses.append(f"p.hand_id IN ({placeholders})")
            params.extend(session_hand_ids)

    where_sql = ('WHERE ' + ' AND '.join(where_clauses)) if where_clauses else ''

    decisions = sqlite_store.query(f"""
        SELECT p.*, h.hero_net, h.datetime, h.hero_cards, h.hand_id as h_hand_id
        FROM preflop_decisions p
        JOIN hands h ON p.hand_id = h.hand_id
        {where_sql}
        ORDER BY p.matches_gto ASC, h.datetime DESC
        LIMIT 200
    """, tuple(params))

    # Summary: aplicamos los mismos filtros para que sea coherente
    summary_where = []
    summary_params = []
    if stake is not None:
        summary_where.append("hand_id IN (SELECT hand_id FROM hands WHERE bb = ?)")
        summary_params.append(stake)
    if session_hand_ids is not None:
        if not session_hand_ids:
            summary_where.append("1 = 0")
        else:
            placeholders = ','.join('?' * len(session_hand_ids))
            summary_where.append(f"hand_id IN ({placeholders})")
            summary_params.extend(session_hand_ids)
    summary_where_sql = ('WHERE ' + ' AND '.join(summary_where)) if summary_where else ''

    summary = sqlite_store.query(f"""
        SELECT situation_type,
               COUNT(*) as total,
               SUM(matches_gto) as matches
        FROM preflop_decisions
        {summary_where_sql}
        GROUP BY situation_type
        ORDER BY total DESC
    """, tuple(summary_params))

    def situation_label(t):
        return {
            'rfi': 'Open (RFI)',
            'facing_open': 'vs Open',
            'facing_3bet': 'vs 3-bet',
            'facing_4bet': 'vs 4-bet',
            'squeeze': 'Squeeze',
            'walk_bb': 'Walk BB',
            'limped_pot': 'vs Limp',
        }.get(t, t)

    return render_template('mistakes.html',
                           decisions=decisions, summary=summary,
                           filter=filter_type, situation_label=situation_label,
                           global_stakes=global_stakes, available_stakes=available_stakes,
                           current_stake=stake,
                           all_sessions=all_sessions_sorted, current_session=current_session,
                           current_session_id=session_id)


@app.route('/postflop')
def postflop():
    """Errores postflop con sugerencias."""
    from analysis.winnings_curve import by_session, get_session_hand_ids
    severity = request.args.get('severity', 'major')
    line_filter = request.args.get('line', '')
    stake = _parse_stake_param()
    session_id = _parse_session_param()

    # Sesiones disponibles
    all_sessions = by_session()
    all_sessions_sorted = sorted(all_sessions, key=lambda s: s['start_iso'], reverse=True)
    current_session = None
    session_hand_ids = None
    if session_id:
        session_hand_ids = get_session_hand_ids(session_id)
        for s in all_sessions_sorted:
            if s['session_id'] == session_id:
                current_session = s
                break

    global_stakes = get_available_stakes()
    available_stakes = get_available_stakes(filter_hand_ids=session_hand_ids)
    if stake is not None and session_hand_ids is not None and available_stakes:
        if not any(abs(s['bb'] - stake) < 1e-9 for s in available_stakes):
            stake = None

    where_clauses = ["d.severity = ?"]
    params = [severity]
    if line_filter:
        where_clauses.append("d.line_type = ?")
        params.append(line_filter)
    if stake is not None:
        where_clauses.append("h.bb = ?")
        params.append(stake)
    if session_hand_ids is not None:
        if not session_hand_ids:
            where_clauses.append("1 = 0")
        else:
            placeholders = ','.join('?' * len(session_hand_ids))
            where_clauses.append(f"d.hand_id IN ({placeholders})")
            params.extend(session_hand_ids)
    where_sql = " AND ".join(where_clauses)

    rows = sqlite_store.query(f"""
        SELECT d.*, h.hero_cards, h.hero_net, h.flop, h.turn, h.river,
               h.hero_position, h.hero_hand_label, h.datetime
        FROM postflop_decisions d
        JOIN hands h ON d.hand_id = h.hand_id
        WHERE {where_sql}
        ORDER BY h.datetime DESC
        LIMIT 100
    """, tuple(params))

    # Para filtros: line types únicos en errores (mismo filtro de sesión/stake)
    lc_where = ["severity = ?"]
    lc_params = [severity]
    if session_hand_ids is not None:
        if not session_hand_ids:
            lc_where.append("1 = 0")
        else:
            placeholders = ','.join('?' * len(session_hand_ids))
            lc_where.append(f"hand_id IN ({placeholders})")
            lc_params.extend(session_hand_ids)
    if stake is not None:
        lc_where.append(f"hand_id IN (SELECT hand_id FROM hands WHERE bb = ?)")
        lc_params.append(stake)
    line_counts = sqlite_store.query(f"""
        SELECT line_type, COUNT(*) as n
        FROM postflop_decisions
        WHERE {" AND ".join(lc_where)}
        GROUP BY line_type
        ORDER BY n DESC
    """, tuple(lc_params))

    from analysis.lines import line_label
    return render_template('postflop.html', mistakes=rows, severity=severity,
                           tag_label=_tag_to_label, line_label=line_label,
                           line_counts=line_counts, current_line=line_filter,
                           global_stakes=global_stakes, available_stakes=available_stakes,
                           current_stake=stake,
                           all_sessions=all_sessions_sorted, current_session=current_session,
                           current_session_id=session_id)


@app.route('/graph')
def graph():
    """Gráfica de winnings, EV ajustado y winrate móvil."""
    from analysis.winnings_curve import winnings_curve, by_session, get_session_hand_ids
    _maybe_backfill_evs()
    stake = _parse_stake_param()
    session_id = _parse_session_param()

    # Sesiones disponibles
    all_sessions = by_session()
    all_sessions_sorted = sorted(all_sessions, key=lambda s: s['start_iso'], reverse=True)

    filter_hand_ids = None
    current_session = None
    if session_id:
        filter_hand_ids = get_session_hand_ids(session_id)
        for s in all_sessions_sorted:
            if s['session_id'] == session_id:
                current_session = s
                break

    global_stakes = get_available_stakes()
    available_stakes = get_available_stakes(filter_hand_ids=filter_hand_ids)
    if stake is not None and filter_hand_ids is not None and available_stakes:
        if not any(abs(s['bb'] - stake) < 1e-9 for s in available_stakes):
            stake = None

    data = winnings_curve(stake=stake, filter_hand_ids=filter_hand_ids)
    sessions = by_session()
    return render_template('graph.html', data=data, sessions=sessions,
                           global_stakes=global_stakes,
                           available_stakes=available_stakes, current_stake=stake,
                           all_sessions=all_sessions_sorted, current_session=current_session,
                           current_session_id=session_id)


@app.route('/hands')
def hands_list():
    from analysis.winnings_curve import by_session, get_session_hand_ids
    try:
        page = int(request.args.get('page', 1))
    except (TypeError, ValueError):
        page = 1
    page = max(page, 1)
    per_page = 50
    offset = (page - 1) * per_page

    stake = _parse_stake_param()
    session_id = _parse_session_param()

    # Sesiones para el selector
    all_sessions = by_session()
    all_sessions_sorted = sorted(all_sessions, key=lambda s: s['start_iso'], reverse=True)
    current_session = None

    # Construir WHERE dinámico
    where_clauses = []
    params_list = []
    session_hand_ids = None
    if session_id:
        session_hand_ids = get_session_hand_ids(session_id)
        if session_hand_ids:
            placeholders = ','.join('?' * len(session_hand_ids))
            where_clauses.append(f"hand_id IN ({placeholders})")
            params_list.extend(session_hand_ids)
        else:
            where_clauses.append("1 = 0")
        for s in all_sessions_sorted:
            if s['session_id'] == session_id:
                current_session = s
                break

    global_stakes = get_available_stakes()
    available_stakes = get_available_stakes(filter_hand_ids=session_hand_ids)
    if stake is not None and session_hand_ids is not None and available_stakes:
        if not any(abs(s['bb'] - stake) < 1e-9 for s in available_stakes):
            stake = None

    if stake is not None:
        where_clauses.append("bb = ?")
        params_list.append(stake)

    where_sql = ""
    if where_clauses:
        where_sql = " WHERE " + " AND ".join(where_clauses)

    total = sqlite_store.query(
        f"SELECT COUNT(*) as n FROM hands{where_sql}", tuple(params_list)
    )[0]['n']
    rows = sqlite_store.query(f"""
        SELECT hand_id, datetime, hero_cards, hero_hand_label,
               hero_position, hero_net, flop, turn, river
        FROM hands{where_sql}
        ORDER BY datetime DESC
        LIMIT ? OFFSET ?
    """, tuple(params_list) + (per_page, offset))

    return render_template('hands_list.html',
                           hands=rows, page=page, total=total, per_page=per_page,
                           total_pages=(total + per_page - 1) // per_page,
                           global_stakes=global_stakes,
                           available_stakes=available_stakes, current_stake=stake,
                           all_sessions=all_sessions_sorted, current_session=current_session,
                           current_session_id=session_id)


@app.route('/hand/<hand_id>')
def hand_detail(hand_id):
    hand = sqlite_store.load_hand(hand_id)
    if not hand:
        abort(404)

    # Cargar decisiones de esta mano
    preflop_dec = sqlite_store.query(
        "SELECT * FROM preflop_decisions WHERE hand_id = ?", (hand_id,)
    )
    postflop_dec = sqlite_store.query(
        """SELECT * FROM postflop_decisions WHERE hand_id = ?
           ORDER BY CASE street WHEN 'flop' THEN 1 WHEN 'turn' THEN 2 WHEN 'river' THEN 3 END,
                    action_index""",
        (hand_id,)
    )

    # Para cada decisión que tenga FE, calcular el histórico en ese tipo de spot
    from analysis.patterns import fe_histogram_for_spot, _size_bucket
    for d in postflop_dec:
        if d.get('fe_required') is not None:
            size_bucket = _size_bucket(d.get('size_pct'))
            # Histórico específico: misma línea + mismo board + mismo bucket de tamaño
            d['fe_history_specific'] = fe_histogram_for_spot(
                d['line_type'],
                board_category=d.get('board_category'),
                size_bucket=size_bucket,
            )
            # Histórico medio: misma línea + mismo bucket de tamaño (sin filtrar por board)
            d['fe_history_size'] = fe_histogram_for_spot(
                d['line_type'],
                size_bucket=size_bucket,
            )
            # Histórico general (solo por tipo de línea)
            d['fe_history_general'] = fe_histogram_for_spot(d['line_type'])
            d['_size_bucket'] = size_bucket

    from analysis.lines import line_label

    advanced = None
    if hand.flop and hand.hero_cards and hand.hero_saw_street('flop'):
        try:
            from analysis.postflop_advanced import advanced_postflop_analysis
            advanced = advanced_postflop_analysis(hand)
        except Exception as e:
            print(f'Error advanced analysis: {e}')

    return render_template('hand_detail.html',
                           hand=hand, preflop_dec=preflop_dec[0] if preflop_dec else None,
                           postflop_dec=postflop_dec, line_label=line_label,
                           advanced=advanced)


@app.route('/by-hand/<label>')
def hands_by_label(label):
    """Lista todas las manos jugadas con un hand label específico (ej. AKs, 72o)."""
    from analysis.winnings_curve import by_session, get_session_hand_ids
    stake = _parse_stake_param()
    session_id = _parse_session_param()

    all_sessions = by_session()
    all_sessions_sorted = sorted(all_sessions, key=lambda s: s['start_iso'], reverse=True)
    current_session = None
    session_hand_ids = None
    if session_id:
        session_hand_ids = get_session_hand_ids(session_id)
        for s in all_sessions_sorted:
            if s['session_id'] == session_id:
                current_session = s
                break

    # WHERE dinámico
    where_clauses = ["hero_hand_label = ?"]
    params_list = [label]
    if stake is not None:
        where_clauses.append("bb = ?")
        params_list.append(stake)
    if session_hand_ids is not None:
        if not session_hand_ids:
            where_clauses.append("1 = 0")
        else:
            placeholders = ','.join('?' * len(session_hand_ids))
            where_clauses.append(f"hand_id IN ({placeholders})")
            params_list.extend(session_hand_ids)
    where_sql = " AND ".join(where_clauses)

    # Stats agregados
    stats_rows = sqlite_store.query(f"""
        SELECT COUNT(*) as n,
               SUM(hero_net) as net,
               SUM(CASE WHEN hero_net > 0 THEN 1 ELSE 0 END) as won,
               SUM(CASE WHEN hero_net < 0 THEN 1 ELSE 0 END) as lost,
               SUM(CASE WHEN hero_net = 0 THEN 1 ELSE 0 END) as broke_even
        FROM hands
        WHERE {where_sql}
    """, tuple(params_list))
    stats = stats_rows[0] if stats_rows else {'n': 0, 'net': 0, 'won': 0, 'lost': 0, 'broke_even': 0}

    # Manos individuales
    hands = sqlite_store.query(f"""
        SELECT hand_id, datetime, hero_cards, hero_position, hero_net,
               flop, turn, river, pot
        FROM hands
        WHERE {where_sql}
        ORDER BY hero_net ASC
    """, tuple(params_list))

    # Por posición
    by_pos = sqlite_store.query(f"""
        SELECT hero_position, COUNT(*) as n, SUM(hero_net) as net
        FROM hands
        WHERE {where_sql}
        GROUP BY hero_position
        ORDER BY net ASC
    """, tuple(params_list))

    return render_template('hands_by_label.html',
                           label=label, stats=stats, hands=hands, by_pos=by_pos,
                           current_session=current_session, current_session_id=session_id,
                           current_stake=stake)


@app.route('/insights')
def insights():
    """Vista de patrones agregados — donde se ve el valor exponencial."""
    stats = aggregate_stats()
    post = postflop_pattern_analysis()

    # Performance por posición
    by_pos = sqlite_store.query("""
        SELECT hero_position, COUNT(*) as n,
               SUM(hero_net) as net,
               AVG(bb) as bb
        FROM hands
        WHERE hero_position IS NOT NULL
        GROUP BY hero_position
    """)

    # Performance por board category (general)
    by_board = sqlite_store.query("""
        SELECT board_category, COUNT(*) as n,
               SUM(CASE WHEN severity != 'ok' THEN 1 ELSE 0 END) as issues,
               SUM(CASE WHEN severity = 'major' THEN 1 ELSE 0 END) as majors
        FROM postflop_decisions
        WHERE board_category != ''
        GROUP BY board_category
        ORDER BY n DESC
    """)

    # Performance por TEXTURA ESPECÍFICA (description detallada)
    by_texture = sqlite_store.query("""
        SELECT board_description, COUNT(*) as n,
               SUM(CASE WHEN severity != 'ok' THEN 1 ELSE 0 END) as issues,
               SUM(CASE WHEN severity = 'major' THEN 1 ELSE 0 END) as majors,
               AVG(equity) as avg_equity
        FROM postflop_decisions
        WHERE board_description != ''
        GROUP BY board_description
        HAVING n >= 2
        ORDER BY n DESC
        LIMIT 20
    """)

    # Performance por tipo de LÍNEA
    by_line = sqlite_store.query("""
        SELECT line_type, COUNT(*) as n,
               SUM(CASE WHEN severity = 'major' THEN 1 ELSE 0 END) as majors,
               SUM(CASE WHEN severity = 'minor' THEN 1 ELSE 0 END) as minors,
               AVG(equity) as avg_equity
        FROM postflop_decisions
        WHERE line_type != '' AND line_type != 'unknown'
        GROUP BY line_type
        ORDER BY n DESC
    """)

    # Equity promedio en spots de Hero
    avg_eq = sqlite_store.query("""
        SELECT
            AVG(CASE WHEN actual_action IN ('bets', 'raises') THEN equity END) as avg_eq_bet,
            AVG(CASE WHEN actual_action = 'calls' THEN equity END) as avg_eq_call,
            AVG(CASE WHEN actual_action = 'folds' THEN equity END) as avg_eq_fold
        FROM postflop_decisions
        WHERE equity IS NOT NULL
    """)

    from analysis.lines import line_label
    return render_template('insights.html',
                           stats=stats, post=post, by_pos=by_pos, by_board=by_board,
                           by_texture=by_texture, by_line=by_line,
                           avg_eq=avg_eq[0] if avg_eq else {},
                           tag_label=_tag_to_label, line_label=line_label)


@app.route('/helper')
def gto_advisor():
    """GTO Advisor interactivo: simulá cualquier escenario."""
    return render_template('gto.html')


@app.route('/showdown_ev')
def showdown_ev():
    """Análisis de EV de calls en showdown."""
    from analysis.call_ev import aggregate_call_ev_cached
    from analysis.winnings_curve import by_session, get_session_hand_ids

    stake = _parse_stake_param()
    session_id = _parse_session_param()

    # Procesa hasta 200 manos por request (~5-8 segundos). Auto-refresh hasta terminar.
    processed_now, pending = _maybe_backfill_call_ev(batch_size=200)

    all_sessions = by_session()
    all_sessions_sorted = sorted(all_sessions, key=lambda s: s['start_iso'], reverse=True)
    current_session = None
    session_hand_ids = None
    if session_id:
        session_hand_ids = get_session_hand_ids(session_id)
        for s in all_sessions_sorted:
            if s['session_id'] == session_id:
                current_session = s
                break

    global_stakes = get_available_stakes()
    available_stakes = get_available_stakes(filter_hand_ids=session_hand_ids)
    if stake is not None and session_hand_ids is not None and available_stakes:
        if not any(abs(s['bb'] - stake) < 1e-9 for s in available_stakes):
            stake = None

    agg = aggregate_call_ev_cached(stake=stake, filter_hand_ids=session_hand_ids)

    show_calls = agg.get('individual_calls', [])[:100]

    if session_hand_ids is not None:
        total_hands = len(session_hand_ids)
    else:
        total_hands = sqlite_store.hand_count()

    return render_template('showdown_ev.html',
                          agg=agg,
                          calls=show_calls,
                          total_hands=total_hands,
                          global_stakes=global_stakes,
                          available_stakes=available_stakes,
                          current_stake=stake,
                          all_sessions=all_sessions_sorted,
                          current_session=current_session,
                          current_session_id=session_id,
                          pending_backfill=pending,
                          processed_now=processed_now)


@app.route('/ranges_editor')
def ranges_editor():
    """Editor de rangos preflop: matriz 13x13 editable."""
    return render_template('ranges_editor.html')


@app.route('/api/ranges/get')
def api_ranges_get():
    """Obtiene el rango actual (efectivo) para una categoría/key."""
    from core.ranges_editor import get_effective_range, range_dict_to_grid

    category = request.args.get('category', 'RFI')
    key = request.args.get('key', 'UTG')

    range_dict = get_effective_range(category, key)
    grid = range_dict_to_grid(range_dict, category)

    # Detectar si hay override activo
    from core.ranges_editor import load_overrides
    has_override = category in load_overrides() and key in load_overrides()[category]

    return jsonify({
        'grid': grid,
        'has_override': has_override,
        'category': category,
        'key': key,
    })


@app.route('/api/ranges/save', methods=['POST'])
def api_ranges_save():
    """Guarda un override de rango."""
    from core.ranges_editor import grid_to_range_dict, set_override
    from core.ranges_advanced import reload_ranges

    data = request.get_json() or {}
    category = data.get('category')
    key = data.get('key')
    grid = data.get('grid', {})

    if not category or not key:
        return jsonify({'ok': False, 'error': 'category y key requeridos'}), 400

    range_dict = grid_to_range_dict(grid, category)
    set_override(category, key, range_dict)

    # Recargar los rangos en memoria para que el Helper los vea actualizados
    reload_ranges()

    return jsonify({'ok': True})


@app.route('/api/ranges/reset', methods=['POST'])
def api_ranges_reset():
    """Elimina el override (vuelve al rango GTO base)."""
    from core.ranges_editor import clear_override
    from core.ranges_advanced import reload_ranges

    data = request.get_json() or {}
    category = data.get('category')
    key = data.get('key')

    cleared = clear_override(category, key)
    reload_ranges()

    return jsonify({'ok': True, 'was_overridden': cleared})


@app.route('/api/ranges/keys')
def api_ranges_keys():
    """Lista las keys disponibles para una categoría."""
    from core.ranges_editor import list_keys
    category = request.args.get('category', 'RFI')
    return jsonify({'keys': list_keys(category)})


@app.route('/api/ranges/export')
def api_ranges_export():
    """Exporta todos los overrides como JSON descargable."""
    from core.ranges_editor import load_overrides
    from flask import Response
    import json as _json

    overrides = load_overrides()
    response = Response(
        _json.dumps(overrides, indent=2, ensure_ascii=False),
        mimetype='application/json',
        headers={'Content-Disposition': 'attachment; filename=ranges_overrides.json'}
    )
    return response


@app.route('/api/ranges/import', methods=['POST'])
def api_ranges_import():
    """Importa overrides desde un JSON."""
    from core.ranges_editor import save_overrides
    from core.ranges_advanced import reload_ranges

    data = request.get_json() or {}
    overrides = data.get('overrides', {})

    save_overrides(overrides)
    reload_ranges()

    return jsonify({'ok': True, 'imported_categories': list(overrides.keys())})


@app.route('/api/ranges/auto_detect_bluffs', methods=['POST'])
def api_ranges_auto_detect_bluffs():
    """
    Auto-detecta bluffs en raises (3-bet/4-bet/5-bet) de una situación.

    Funciona para VS_RFI, VS_3BET, VS_4BET.

    Heurística:
    - Premium (AA-JJ, AKs, AQs, KQs) → value
    - Blockers clásicos (A2s-A5s, K5s-K9s) → bluff
    - Suited connectors light (T9s, JTs, QTs) → bluff
    - Pocket pairs pequeños 22-66 → bluff
    """
    from core.ranges_editor import auto_detect_bluffs_in_raises, set_override, get_effective_range
    from core.ranges_advanced import reload_ranges

    data = request.get_json() or {}
    category = data.get('category')
    key = data.get('key')
    apply = data.get('apply', False)

    if not category or not key:
        return jsonify({'ok': False, 'error': 'category y key requeridos'}), 400

    if category not in ('VS_RFI', 'VS_3BET', 'VS_4BET'):
        return jsonify({'ok': False, 'error': f'category {category} no soportada'}), 400

    classifications = auto_detect_bluffs_in_raises(category, key)
    bluffs = [h for h, c in classifications.items() if c == 'bluff']
    values = [h for h, c in classifications.items() if c == 'value']

    if apply:
        # Aplicar cambios: separar raises en value y bluff
        current = dict(get_effective_range(category, key))

        # Determinar las keys del rango según la categoría
        if category == 'VS_RFI':
            raise_value_key = '3bet_value'
            raise_bluff_key = '3bet_bluff'
        elif category == 'VS_3BET':
            raise_value_key = '4bet_value'
            raise_bluff_key = '4bet_bluff'
        elif category == 'VS_4BET':
            raise_value_key = '5bet_jam'
            raise_bluff_key = None  # No hay 5-bet bluff en esta cat

        # Reclasificar todos los raises actuales
        all_raises = set(current.get(raise_value_key, []))
        if raise_bluff_key:
            all_raises.update(current.get(raise_bluff_key, []))

        new_value = []
        new_bluff = []
        for h in all_raises:
            if classifications.get(h) == 'bluff' and raise_bluff_key:
                new_bluff.append(h)
            else:
                new_value.append(h)

        current[raise_value_key] = new_value
        if raise_bluff_key:
            current[raise_bluff_key] = new_bluff

        set_override(category, key, current)
        reload_ranges()

    return jsonify({
        'ok': True,
        'category': category,
        'key': key,
        'bluffs_detected': bluffs,
        'values_kept': values,
        'total_bluffs': len(bluffs),
        'applied': apply,
    })


@app.route('/api/gto', methods=['POST'])
def api_gto():
    """API del advisor."""
    data = request.get_json() or {}
    mode = data.get('mode', 'cash')
    scenario = data.get('scenario')
    hero_pos = data.get('hero_pos')
    hero_hand = data.get('hand')
    opener_pos = data.get('opener_pos')
    threebetter_pos = data.get('threebetter_pos')
    fourbetter_pos = data.get('fourbetter_pos')

    if not scenario or not hero_pos or not hero_hand:
        return jsonify({'action': '?', 'role': '?', 'explanation': 'Faltan datos.'})

    if mode == 'mtt':
        result = _mtt_advice(
            scenario, hero_pos, hero_hand,
            opener_pos=opener_pos,
            threebetter_pos=threebetter_pos,
            fourbetter_pos=fourbetter_pos,
        )
        return jsonify(result)

    result = advise(scenario, hero_pos, hero_hand,
                    opener_pos=opener_pos,
                    threebetter_pos=threebetter_pos,
                    fourbetter_pos=fourbetter_pos)
    return jsonify(result)


@app.route('/api/gto/matrix', methods=['POST'])
def api_gto_matrix():
    """Devuelve los rangos para cada mano con frecuencias.

    Aplica overrides del editor encima de los rangos GTO base.
    """
    data = request.get_json() or {}
    mode = data.get('mode', 'cash')
    scenario = data.get('scenario')
    hero_pos = data.get('hero_pos')
    opener_pos = data.get('opener_pos')
    threebetter_pos = data.get('threebetter_pos')
    fourbetter_pos = data.get('fourbetter_pos')

    if mode == 'mtt':
        range_dict = _mtt_range_for_spot(
            scenario, hero_pos,
            opener_pos=opener_pos,
            threebetter_pos=threebetter_pos,
            fourbetter_pos=fourbetter_pos,
        )
        return jsonify(_matrix_from_range(range_dict))

    # Usar rangos efectivos (overrides del editor aplicados sobre base)
    from core.ranges_editor import get_effective_range

    range_dict = None
    if scenario == 'rfi':
        range_dict = get_effective_range('RFI', hero_pos)
    elif scenario == 'facing_open':
        key = f'{hero_pos}_vs_{opener_pos}'
        range_dict = get_effective_range('VS_RFI', key)
    elif scenario == 'facing_3bet':
        key = f'{hero_pos}_vs_{threebetter_pos}'
        range_dict = get_effective_range('VS_3BET', key)
    elif scenario == 'facing_4bet':
        key = f'{hero_pos}_vs_{fourbetter_pos}'
        range_dict = get_effective_range('VS_4BET', key)
    elif scenario == 'squeeze':
        key = f'{hero_pos}_squeeze_vs_{opener_pos}'
        range_dict = get_effective_range('SQUEEZE', key)

    if not range_dict:
        return jsonify({})

    # Aplastar: mano → {role, freq}
    matrix = {}
    for role, hands in range_dict.items():
        if role.startswith('_'):  # campos internos como _mixed_actions
            continue
        if isinstance(hands, list):
            for h in hands:
                matrix[h] = {'role': role, 'freq': 100}

    # Manos mixed: priorizar acción guardada por el editor
    mixed_freq = range_dict.get('mixed_freq', {})
    mixed_actions = range_dict.get('_mixed_actions', {})

    for hand, freq in mixed_freq.items():
        if freq >= 30:
            if hand in mixed_actions:
                primary = mixed_actions[hand]
            else:
                from core.ranges_advanced import _infer_mixed_action
                primary = _infer_mixed_action(hand, range_dict)
            matrix[hand] = {
                'role': 'mixed',
                'freq': freq,
                'primary': primary
            }

    return jsonify(matrix)


@app.route('/hand/<hand_id>/download')
def hand_download(hand_id):
    """Descarga la mano completa como .txt legible (formato propio)."""
    from analysis.hand_export import export_hand_full
    from flask import Response
    text = export_hand_full(hand_id)
    if not text:
        abort(404)
    return Response(text,
                    mimetype='text/plain',
                    headers={'Content-Disposition': f'attachment; filename=mano_{hand_id}.txt'})


@app.route('/hand/<hand_id>/download_gtowizard')
def hand_download_gtowizard(hand_id):
    """Descarga la mano en formato GGPoker original (compatible con GTO Wizard).
    GTO Wizard acepta hand histories de GGPoker directamente."""
    from flask import Response

    row = sqlite_store.query(
        "SELECT raw_text FROM hands WHERE hand_id = ?", (hand_id,)
    )
    if not row or not row[0].get('raw_text'):
        # Fallback: intentar reconstruir desde uploads si está disponible
        # o devolver mensaje de error
        return Response(
            f"Hand history original no disponible para esta mano.\n\n"
            f"Posible causa: esta mano fue cargada antes de la actualización\n"
            f"que guarda el texto crudo. Subí de nuevo el archivo de uploads\n"
            f"que contenía la mano {hand_id} para regenerarla.",
            mimetype='text/plain',
            status=404
        )

    raw_text = row[0]['raw_text']
    # GTO Wizard espera un .txt con uno o más bloques de HH separados por línea en blanco
    # Aseguramos formato limpio
    if not raw_text.endswith('\n\n'):
        raw_text = raw_text.rstrip() + '\n\n'

    return Response(
        raw_text,
        mimetype='text/plain',
        headers={
            'Content-Disposition': f'attachment; filename=GG_{hand_id}_gtowizard.txt'
        }
    )


@app.route('/study')
def study():
    """Página dedicada a manos importantes para estudiar en el solver."""
    from analysis.study_hands import all_study_categories
    cats = all_study_categories()
    return render_template('study.html', cats=cats)


@app.route('/bluff_analyzer')
def bluff_analyzer():
    """Análisis de tus faroles en river: cuándo funcionan y cuándo no."""
    from analysis.patterns import bluff_river_analysis
    from analysis.winnings_curve import by_session, get_session_hand_ids

    stake = _parse_stake_param()
    session_id = _parse_session_param()

    all_sessions = by_session()
    all_sessions_sorted = sorted(all_sessions, key=lambda s: s['start_iso'], reverse=True)
    current_session = None
    session_hand_ids = None
    if session_id:
        session_hand_ids = get_session_hand_ids(session_id)
        for s in all_sessions_sorted:
            if s['session_id'] == session_id:
                current_session = s
                break

    global_stakes = get_available_stakes()
    available_stakes = get_available_stakes(filter_hand_ids=session_hand_ids)
    if stake is not None and session_hand_ids is not None and available_stakes:
        if not any(abs(s['bb'] - stake) < 1e-9 for s in available_stakes):
            stake = None

    result = bluff_river_analysis(stake=stake, filter_hand_ids=session_hand_ids)

    return render_template('bluff_analyzer.html',
                           result=result,
                           global_stakes=global_stakes,
                           available_stakes=available_stakes,
                           current_stake=stake,
                           all_sessions=all_sessions_sorted,
                           current_session=current_session,
                           current_session_id=session_id)


@app.route('/export/hand/<hand_id>')
def export_hand_route(hand_id):
    """Página de export para una mano específica."""
    from analysis.solver_export import export_hand
    result = export_hand(hand_id)
    if not result:
        abort(404)
    return render_template('solver_export.html',
                           data=result['data'],
                           text=result['text'],
                           json_str=result['json'])


@app.route('/export/hand/<hand_id>/download/<format>')
def export_hand_download(hand_id, format):
    """Descarga el export en formato Desktop Postflop (configurations.json)."""
    from analysis.solver_export import export_hand
    from flask import Response
    result = export_hand(hand_id)
    if not result:
        abort(404)

    if format == 'desktop-postflop':
        # Nombre descriptivo: mano_AQs_BTN_HD2864037368.json
        data = result['data']
        label = data.get('hero_hand_label', 'unknown')
        pos = data.get('hero_position', '??')
        # Limpiar caracteres problemáticos
        safe_label = label.replace('/', '_').replace(' ', '')
        filename = f"mano_{safe_label}_{pos}_{hand_id}.json"
        return Response(result['desktop_postflop'],
                        mimetype='application/json',
                        headers={'Content-Disposition': f'attachment; filename={filename}'})
    else:
        abort(404)


if __name__ == '__main__':
    sqlite_store.init_db()
    n = sqlite_store.hand_count()
    print(f"\n{'='*60}\nGG Poker Analyzer v2\n{'='*60}")
    print(f"Manos en DB: {n}")
    print(f"Abrí: http://127.0.0.1:5000\n{'='*60}\n")
    app.run(debug=False, host='127.0.0.1', port=5000)
