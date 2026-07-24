"""
Export de manos al formato que entiende cualquier solver.

Genera:
- Texto formateado pegable
- JSON estructurado standard (PIO-compatible)
- (Futuro) JSON específico de Desktop Postflop

Los rangos se sacan automáticamente del GTO Advisor del analyzer
según las posiciones y las acciones preflop.
"""

import json
from typing import Dict, List, Optional, Tuple
from core.models import Hand
from core.ranges_advanced import RFI, VS_RFI, VS_3BET, VS_4BET, SQUEEZE, _infer_mixed_action
from core.ranges_editor import get_effective_range
from db import sqlite_store


# ============================================================
# DETECCIÓN DE LA SITUACIÓN PREFLOP
# ============================================================

def detect_preflop_situation(hand: Hand) -> Dict:
    """
    Detecta el contexto preflop:
    - quién abrió, quién 3-beteó, quién calleó
    - posiciones reales
    Devuelve dict con info para sacar rangos correctos.
    """
    if not hand.hero:
        return {}

    pf_actions = [a for a in hand.preflop_actions if a.action not in ('posts',)]
    actions_aggressive = [a for a in pf_actions if a.action in ('raises', 'bets')]

    info = {
        'hero': hand.hero,
        'hero_pos': hand.position_of(hand.hero),
        'opener': None,
        'opener_pos': None,
        'threebetter': None,
        'threebetter_pos': None,
        'fourbetter': None,
        'fourbetter_pos': None,
        'callers': [],
        'situation': 'unknown',
    }

    # Detectar opener, 3-bettor, 4-bettor
    if len(actions_aggressive) >= 1:
        info['opener'] = actions_aggressive[0].player
        info['opener_pos'] = hand.position_of(actions_aggressive[0].player)
    if len(actions_aggressive) >= 2:
        info['threebetter'] = actions_aggressive[1].player
        info['threebetter_pos'] = hand.position_of(actions_aggressive[1].player)
    if len(actions_aggressive) >= 3:
        info['fourbetter'] = actions_aggressive[2].player
        info['fourbetter_pos'] = hand.position_of(actions_aggressive[2].player)

    # Callers (jugadores que solo calleán al opener, no incluye blinds posteadas)
    # Un call cuenta si hubo un raise antes (post-raise call), no si es solo limp
    saw_raise = False
    for a in pf_actions:
        if a.action == 'raises' or (a.action == 'bets' and a.amount > hand.bb):
            saw_raise = True
        elif a.action == 'calls' and saw_raise and a.player != hand.hero and a.player != info['opener']:
            info['callers'].append(a.player)

    # Situación de Hero
    if info['hero'] == info['opener']:
        if info['threebetter']:
            if info['fourbetter']:
                info['situation'] = 'facing_4bet'
            else:
                info['situation'] = 'facing_3bet'
        elif info['callers']:
            info['situation'] = 'open_called'
        else:
            info['situation'] = 'opened'
    elif info['hero'] == info['threebetter']:
        info['situation'] = '3bet_as_hero'
    elif info['opener']:
        # Hero defendió contra un open
        if info['threebetter'] and info['threebetter'] != info['hero']:
            info['situation'] = 'cold_called_3bet'  # raro
        elif info['callers'] and len(info['callers']) >= 1:
            info['situation'] = 'squeeze_situation'
        else:
            info['situation'] = 'facing_open'

    return info


# ============================================================
# RANGOS PARA EL SOLVER
# ============================================================

def get_hero_range(hand: Hand, info: Dict) -> List[str]:
    """Saca el rango plausible de Hero según la situación."""
    hero_pos = info['hero_pos']
    if not hero_pos:
        return _default_range()

    sit = info['situation']

    if sit == 'opened' or sit == 'open_called':
        # Hero abrió
        if hero_pos in RFI:
            rd = RFI[hero_pos]
            return rd.get('value', []) + rd.get('mixed', [])

    elif sit == 'facing_open':
        # Hero defendió contra open. Usar rango call de VS_RFI
        key = f'{hero_pos}_vs_{info["opener_pos"]}'
        if key in VS_RFI:
            return VS_RFI[key].get('call', [])

    elif sit == 'facing_3bet':
        # Hero abrió y enfrentó 3-bet. Usa rango call de VS_3BET
        key = f'{hero_pos}_vs_{info["threebetter_pos"]}'
        if key in VS_3BET:
            return VS_3BET[key].get('call', [])

    elif sit == '3bet_as_hero':
        # Hero 3-beteo. Usar value+bluff del rango 3-bet
        key = f'{hero_pos}_vs_{info["opener_pos"]}'
        if key in VS_RFI:
            rd = VS_RFI[key]
            return rd.get('3bet_value', []) + rd.get('3bet_bluff', [])

    elif sit == 'squeeze_situation':
        # Hero squeezeo desde BB o SB
        key = f'{hero_pos}_squeeze_vs_{info["opener_pos"]}'
        if key in SQUEEZE:
            rd = SQUEEZE[key]
            return rd.get('value', []) + rd.get('bluff', [])

    return _default_range()


def get_villain_range(hand: Hand, info: Dict) -> List[str]:
    """Saca el rango plausible del villano más relevante."""
    sit = info['situation']

    if sit == 'opened' or sit == 'open_called':
        # Villano más relevante: caller(s). Usar VS_RFI[caller_pos][call]
        if info['callers']:
            caller = info['callers'][0]
            caller_pos = hand.position_of(caller)
            opener_pos = info['opener_pos']
            if caller_pos and opener_pos:
                key = f'{caller_pos}_vs_{opener_pos}'
                if key in VS_RFI:
                    return VS_RFI[key].get('call', [])

    elif sit == 'facing_3bet':
        # Villano 3-beteo. Usar value+bluff del 3-bettor
        threebetter_pos = info['threebetter_pos']
        opener_pos = info['opener_pos']
        if threebetter_pos and opener_pos:
            key = f'{threebetter_pos}_vs_{opener_pos}'
            if key in VS_RFI:
                rd = VS_RFI[key]
                return rd.get('3bet_value', []) + rd.get('3bet_bluff', [])

    elif sit == 'facing_open':
        # Villano abrió. Usar RFI completo
        if info['opener_pos'] in RFI:
            rd = RFI[info['opener_pos']]
            return rd.get('value', []) + rd.get('mixed', [])

    elif sit == '3bet_as_hero':
        # Villano abrió. Usar rango RFI del opener
        if info['opener_pos'] in RFI:
            rd = RFI[info['opener_pos']]
            return rd.get('value', []) + rd.get('mixed', [])

    return _default_range()


def _default_range() -> List[str]:
    return ['AA','KK','QQ','JJ','TT','99','88','77','AKs','AKo','AQs','AQo','AJs','KQs','KJs','QJs','JTs']


def _entries_from_labels(labels: List[str]) -> List[Dict]:
    return [{'hand': h, 'action': 'unknown', 'freq': 100} for h in labels]


def _entries_from_range_dict(range_dict: Dict) -> List[Dict]:
    """Convierte range_dict en lista ponderada mano/frecuencia/accion."""
    if not range_dict:
        return _entries_from_labels(_default_range())

    entries = {}
    for role, hands in range_dict.items():
        if role in ('mixed', 'mixed_freq', '_mixed_actions') or not isinstance(hands, list):
            continue
        for hand in hands:
            entries[hand] = {'hand': hand, 'action': role, 'freq': 100}

    mixed_freq = range_dict.get('mixed_freq', {}) or {}
    mixed_actions = range_dict.get('_mixed_actions', {}) or {}
    for hand, freq in mixed_freq.items():
        action = mixed_actions.get(hand) or _infer_mixed_action(hand, range_dict)
        entries[hand] = {'hand': hand, 'action': action, 'freq': int(freq)}

    return sorted(entries.values(), key=lambda e: (-e['freq'], e['hand']))


def _labels_from_entries(entries: List[Dict], min_freq: int = 15) -> List[str]:
    labels = [e['hand'] for e in entries if int(e.get('freq', 0)) >= min_freq]
    return list(dict.fromkeys(labels))


def _weighted_text(entries: List[Dict]) -> str:
    if not entries:
        return ''
    return ', '.join(f"{e['hand']}:{int(e.get('freq', 100))}%({e.get('action', 'unknown')})" for e in entries)


def _choose_primary_caller(hand: Hand, info: Dict) -> Optional[str]:
    callers = info.get('callers', []) or []
    if not callers:
        return None
    flop_players = {a.player for a in hand.actions_by_street('flop')}
    callers_on_flop = [p for p in callers if p in flop_players]
    return callers_on_flop[0] if callers_on_flop else callers[0]


def get_hero_range_enhanced(hand: Hand, info: Dict) -> Tuple[List[str], List[Dict], str]:
    hero_pos = info.get('hero_pos')
    if not hero_pos:
        fallback = _entries_from_labels(_default_range())
        return _labels_from_entries(fallback), fallback, 'default'

    sit = info.get('situation')
    range_dict = None
    source = 'default'

    if sit in ('opened', 'open_called'):
        range_dict = get_effective_range('RFI', hero_pos)
        source = f'RFI:{hero_pos}'
    elif sit == 'facing_open':
        key = f'{hero_pos}_vs_{info.get("opener_pos")}'
        range_dict = get_effective_range('VS_RFI', key)
        source = f'VS_RFI:{key}'
    elif sit == 'facing_3bet':
        key = f'{hero_pos}_vs_{info.get("threebetter_pos")}'
        range_dict = get_effective_range('VS_3BET', key)
        source = f'VS_3BET:{key}'
    elif sit == 'facing_4bet':
        key = f'{hero_pos}_vs_{info.get("fourbetter_pos")}'
        range_dict = get_effective_range('VS_4BET', key)
        source = f'VS_4BET:{key}'
    elif sit == '3bet_as_hero':
        key = f'{hero_pos}_vs_{info.get("opener_pos")}'
        range_dict = get_effective_range('VS_RFI', key)
        source = f'VS_RFI:{key}'
    elif sit == 'squeeze_situation':
        key = f'{hero_pos}_squeeze_vs_{info.get("opener_pos")}'
        range_dict = get_effective_range('SQUEEZE', key)
        source = f'SQUEEZE:{key}'

    entries = _entries_from_range_dict(range_dict)
    labels = _labels_from_entries(entries)
    if not labels:
        fallback = _entries_from_labels(_default_range())
        return _labels_from_entries(fallback), fallback, 'default'
    return labels, entries, source


def get_villain_range_enhanced(hand: Hand, info: Dict) -> Tuple[List[str], List[Dict], str]:
    sit = info.get('situation')
    range_dict = None
    source = 'default'

    if sit in ('opened', 'open_called'):
        caller = _choose_primary_caller(hand, info)
        caller_pos = hand.position_of(caller) if caller else None
        opener_pos = info.get('opener_pos')
        if caller_pos and opener_pos:
            key = f'{caller_pos}_vs_{opener_pos}'
            range_dict = get_effective_range('VS_RFI', key)
            source = f'VS_RFI:{key}'
    elif sit == 'facing_3bet':
        threebetter_pos = info.get('threebetter_pos')
        opener_pos = info.get('opener_pos')
        if threebetter_pos and opener_pos:
            key = f'{threebetter_pos}_vs_{opener_pos}'
            range_dict = get_effective_range('VS_RFI', key)
            source = f'VS_RFI:{key}'
    elif sit == 'facing_open':
        opener_pos = info.get('opener_pos')
        if opener_pos:
            range_dict = get_effective_range('RFI', opener_pos)
            source = f'RFI:{opener_pos}'
    elif sit == '3bet_as_hero':
        opener_pos = info.get('opener_pos')
        if opener_pos:
            range_dict = get_effective_range('RFI', opener_pos)
            source = f'RFI:{opener_pos}'
    elif sit == 'facing_4bet':
        fourbetter_pos = info.get('fourbetter_pos')
        threebetter_pos = info.get('threebetter_pos')
        if fourbetter_pos and threebetter_pos:
            key = f'{fourbetter_pos}_vs_{threebetter_pos}'
            range_dict = get_effective_range('VS_3BET', key)
            source = f'VS_3BET:{key}'

    entries = _entries_from_range_dict(range_dict)
    labels = _labels_from_entries(entries)
    if not labels:
        fallback = _entries_from_labels(_default_range())
        return _labels_from_entries(fallback), fallback, 'default'
    return labels, entries, source


# ============================================================
# DETECCIÓN DE POSICIÓN POSTFLOP (OOP / IP)
# ============================================================

def hero_position_postflop(hand: Hand, info: Dict) -> str:
    """¿Hero es OOP o IP postflop?"""
    if not hand.hero or not hand.flop:
        return 'unknown'

    # En 6-max:
    # IP es quien está más cerca del botón postflop
    # Orden de actuación postflop: SB, BB, UTG, MP, CO, BTN
    flop_actions = hand.actions_by_street('flop')
    if not flop_actions:
        return 'unknown'

    # Quién actúa primero en flop = OOP
    first = flop_actions[0].player
    last = flop_actions[-1].player

    # Si solo hay 2 jugadores, simple
    players_postflop = set(a.player for a in flop_actions)
    if hand.hero == first:
        return 'OOP'
    if hand.hero == last:
        return 'IP'

    # Multiway: Hero puede estar en el medio
    return 'middle'


# ============================================================
# CÁLCULO DE STACK EFECTIVO Y POT AL FLOP
# ============================================================

def compute_pot_and_stacks(hand: Hand) -> Tuple[float, float]:
    """Devuelve (pot_al_flop, stack_efectivo)."""
    pot = hand.sb + hand.bb
    invests = {}  # player -> total invertido preflop

    for a in hand.preflop_actions:
        if a.action == 'posts':
            invests[a.player] = invests.get(a.player, 0) + a.amount
            pot += a.amount
        elif a.action == 'calls':
            invests[a.player] = invests.get(a.player, 0) + a.amount
            pot += a.amount
        elif a.action == 'bets':
            invests[a.player] = invests.get(a.player, 0) + a.amount
            pot += a.amount
        elif a.action == 'raises':
            already = invests.get(a.player, 0)
            new_invest = a.total - already
            invests[a.player] = a.total
            pot += new_invest

    # Stack efectivo: el menor stack de los jugadores que vieron flop
    flop_players = set(a.player for a in hand.actions_by_street('flop'))
    if not flop_players:
        return pot, 0

    # Stack al inicio - lo invertido preflop
    eff_stacks = []
    for p in flop_players:
        starting = next((s.stack for s in hand.seats if s.player == p), 0)
        eff_stacks.append(starting - invests.get(p, 0))

    return pot, min(eff_stacks) if eff_stacks else 0


# ============================================================
# SIZINGS USADOS EN LA MANO
# ============================================================

def extract_sizings_used(hand: Hand) -> Dict:
    """Extrae los sizings reales que se usaron en cada calle."""
    sizings = {'flop': [], 'turn': [], 'river': []}

    # Calcular pot al inicio de cada calle
    initial_pot, _ = compute_pot_and_stacks(hand)

    for street in ['flop', 'turn', 'river']:
        actions = hand.actions_by_street(street)
        # Para flop, el pot inicial es initial_pot
        # Para turn, hay que sumar lo invertido en flop
        # Para river, sumar flop + turn

        pot_before = initial_pot
        if street == 'turn':
            for a in hand.flop_actions:
                if a.action in ('calls', 'bets'):
                    pot_before += a.amount
                elif a.action == 'raises':
                    pot_before += a.total
        elif street == 'river':
            for a in hand.flop_actions + hand.turn_actions:
                if a.action in ('calls', 'bets'):
                    pot_before += a.amount
                elif a.action == 'raises':
                    pot_before += a.total

        for a in actions:
            if a.action == 'bets':
                pct = (a.amount / max(pot_before, 0.01)) * 100 if pot_before > 0 else 0
                sizings[street].append({
                    'player': a.player,
                    'action': 'bet',
                    'size': a.amount,
                    'pct': pct,
                    'role': 'hero' if a.player == hand.hero else 'villain',
                })
                pot_before += a.amount
            elif a.action == 'raises':
                # El raise total es lo que pone arriba del bet anterior
                pct = (a.total / max(pot_before, 0.01)) * 100 if pot_before > 0 else 0
                sizings[street].append({
                    'player': a.player,
                    'action': 'raise',
                    'size': a.total,
                    'pct': pct,
                    'role': 'hero' if a.player == hand.hero else 'villain',
                })
                pot_before += a.total
            elif a.action == 'calls':
                pot_before += a.amount

    return sizings


# ============================================================
# FORMATO PIO/STANDARD (TEXTO PEGABLE)
# ============================================================

def to_pio_range(hand_list: List[str]) -> str:
    """Convierte ['AA','KK','AKs'] al formato PIO standard 'AA,KK,AKs'."""
    return ','.join(hand_list)


def build_solver_export(hand: Hand) -> Dict:
    """
    Construye un dict completo con toda la info necesaria para el solver.
    """
    info = detect_preflop_situation(hand)
    pot, eff_stack = compute_pot_and_stacks(hand)

    hero_range, hero_range_entries, hero_range_source = get_hero_range_enhanced(hand, info)
    villain_range, villain_range_entries, villain_range_source = get_villain_range_enhanced(hand, info)
    hero_pf_pos = hero_position_postflop(hand, info)

    sizings = extract_sizings_used(hand)

    # Cartas de Hero
    hero_cards_str = ''
    if hand.hero_cards:
        hero_cards_str = ' '.join(str(c) for c in hand.hero_cards)

    # Board
    flop_str = ' '.join(str(c) for c in hand.flop) if hand.flop else ''
    turn_str = str(hand.turn) if hand.turn else ''
    river_str = str(hand.river) if hand.river else ''

    return {
        'hand_id': hand.hand_id,
        'datetime': str(hand.datetime) if hand.datetime else '',
        'hero_position': info['hero_pos'],
        'hero_postflop_pos': hero_pf_pos,
        'opener_position': info['opener_pos'],
        'threebetter_position': info['threebetter_pos'],
        'situation': info['situation'],

        'effective_stack': eff_stack,
        'pot_at_flop': pot,
        'small_blind': hand.sb,
        'big_blind': hand.bb,

        'board': {
            'flop': flop_str,
            'turn': turn_str,
            'river': river_str,
        },

        'hero_hand': hero_cards_str,
        'hero_hand_label': hand.hero_hand_label() if callable(hand.hero_hand_label) else hand.hero_hand_label,

        'hero_range': hero_range,
        'villain_range': villain_range,
        'hero_range_pio': to_pio_range(hero_range),
        'villain_range_pio': to_pio_range(villain_range),
        'hero_range_weighted': hero_range_entries,
        'villain_range_weighted': villain_range_entries,
        'hero_range_weighted_text': _weighted_text(hero_range_entries),
        'villain_range_weighted_text': _weighted_text(villain_range_entries),
        'hero_range_source': hero_range_source,
        'villain_range_source': villain_range_source,

        'sizings_used': sizings,
        'net': hand.hero_net,
    }


# ============================================================
# FORMATO TEXTO PEGABLE
# ============================================================

def format_as_text(export: Dict) -> str:
    """Genera un texto bien formateado para pegar en cualquier lugar."""
    lines = []
    lines.append('=' * 60)
    lines.append(f'EXPORT PARA SOLVER · Mano {export["hand_id"]}')
    lines.append('=' * 60)
    lines.append('')

    lines.append('CONFIGURACIÓN BÁSICA')
    lines.append('-' * 40)
    lines.append(f'Pot al flop:        ${export["pot_at_flop"]:.2f}')
    lines.append(f'Stack efectivo:     ${export["effective_stack"]:.2f}')
    lines.append(f'Stacks en BB:       {export["effective_stack"] / max(export["big_blind"], 0.01):.0f}bb')
    lines.append(f'Rake típico:        5%, cap aplicable según stake')
    lines.append('')

    lines.append('POSICIONES')
    lines.append('-' * 40)
    lines.append(f'Hero position:      {export["hero_position"]}')
    lines.append(f'Hero postflop:      {export["hero_postflop_pos"]}')
    lines.append(f'Situación preflop:  {export["situation"]}')
    if export['opener_position']:
        lines.append(f'Opener:             {export["opener_position"]}')
    if export['threebetter_position']:
        lines.append(f'3-bettor:           {export["threebetter_position"]}')
    lines.append('')

    lines.append('BOARD')
    lines.append('-' * 40)
    lines.append(f'Flop:               {export["board"]["flop"]}')
    if export['board']['turn']:
        lines.append(f'Turn:               {export["board"]["turn"]}')
    if export['board']['river']:
        lines.append(f'River:              {export["board"]["river"]}')
    lines.append('')

    lines.append('TU MANO ESPECÍFICA')
    lines.append('-' * 40)
    lines.append(f'Cards:              {export["hero_hand"]}  ({export["hero_hand_label"]})')
    lines.append('')

    # Determinar quién es OOP y quién IP para el solver
    if export['hero_postflop_pos'] == 'OOP':
        oop_label = f"Hero ({export['hero_position']})"
        ip_label = 'Villain'
        oop_range = export['hero_range_pio']
        ip_range = export['villain_range_pio']
    elif export['hero_postflop_pos'] == 'IP':
        oop_label = 'Villain'
        ip_label = f"Hero ({export['hero_position']})"
        oop_range = export['villain_range_pio']
        ip_range = export['hero_range_pio']
    else:
        oop_label = 'Player 1'
        ip_label = 'Player 2'
        oop_range = export['hero_range_pio']
        ip_range = export['villain_range_pio']

    lines.append(f'OOP RANGE ({oop_label})')
    lines.append('-' * 40)
    lines.append(oop_range)
    lines.append('')

    lines.append(f'IP RANGE ({ip_label})')
    lines.append('-' * 40)
    lines.append(ip_range)
    lines.append('')

    lines.append('RANGOS PONDERADOS (DEBUG / ESTUDIO)')
    lines.append('-' * 40)
    lines.append(f'Hero source:        {export.get("hero_range_source", "n/a")}')
    lines.append(f'Villain source:     {export.get("villain_range_source", "n/a")}')
    lines.append('Hero weighted:')
    lines.append(export.get('hero_range_weighted_text', ''))
    lines.append('Villain weighted:')
    lines.append(export.get('villain_range_weighted_text', ''))
    lines.append('')

    lines.append('SIZINGS USADOS EN LA MANO')
    lines.append('-' * 40)
    for street in ['flop', 'turn', 'river']:
        sizings = export['sizings_used'][street]
        if sizings:
            lines.append(f'{street.upper()}:')
            for s in sizings:
                role_label = '★ HERO' if s['role'] == 'hero' else 'villain'
                lines.append(f"  {role_label} {s['action']}: ${s['size']:.2f}  ({s['pct']:.0f}% pot)")
    lines.append('')

    lines.append('RESULTADO DE LA MANO')
    lines.append('-' * 40)
    lines.append(f'Net Hero:           ${export["net"]:+.2f}')
    lines.append('')

    lines.append('INSTRUCCIONES PARA EL SOLVER')
    lines.append('-' * 40)
    lines.append('1. Abrí WASM Postflop, Desktop Postflop, GTO+, PIO, etc.')
    lines.append('2. Configurá pot inicial y stack efectivo arriba')
    lines.append('3. Pegá OOP range en el slot del jugador OOP')
    lines.append('4. Pegá IP range en el slot del jugador IP')
    lines.append('5. Pegá flop como board inicial')
    lines.append('6. Bet sizes recomendados: 33, 50, 75, 125, all-in')
    lines.append('7. Run solver y mirá tu mano específica en los resultados')
    lines.append('')
    lines.append('=' * 60)

    return '\n'.join(lines)


# ============================================================
# FORMATO JSON ESTRUCTURADO (PIO-compatible)
# ============================================================

def format_as_json(export: Dict) -> str:
    """JSON estructurado pegable o procesable por otras herramientas."""
    return json.dumps(export, indent=2, ensure_ascii=False)


# ============================================================
# FORMATO DESKTOP POSTFLOP (configurations.json importable)
# ============================================================

def format_as_desktop_postflop(export: Dict) -> str:
    """
    Genera un JSON con el formato exacto que Desktop Postflop importa.

    Todos los valores monetarios en BB (convención estándar del solver).
    Sizings GTO típicos.
    """
    # Convertir $ a BB usando la BB de la mano
    bb = export['big_blind']
    if bb <= 0:
        bb = 0.02  # fallback NL2

    starting_pot_bb = max(1, round(export['pot_at_flop'] / bb))
    effective_stack_bb = round(export['effective_stack'] / bb)

    # Caso edge: all-in preflop o sin flop
    # Si stack efectivo es 0 o muy bajo, no tiene sentido configurar postflop
    if effective_stack_bb < 5:
        # Generar config "showdown only" con stack pequeño para no romper el solver
        # Pero lo más correcto es avisar que esta mano no necesita solver
        effective_stack_bb = max(effective_stack_bb, 1)

    rake_percent = 5  # NL2-NL10 standard
    rake_cap_bb = round(0.05 / bb * 10) / 10 if bb > 0 else 2.5

    # Nombre descriptivo: AQs_BTN o T9o_BB_vs_3bet, etc.
    label = export.get('hero_hand_label', 'unknown')
    pos = export.get('hero_position', '??')
    situation = export.get('situation', '')
    sit_short = {
        'opened': 'open',
        'open_called': 'open_called',
        'facing_open': 'def',
        'facing_3bet': 'vs3bet',
        'facing_4bet': 'vs4bet',
        '3bet_as_hero': '3bet',
        'squeeze_situation': 'squeeze',
    }.get(situation, '')
    name_parts = [label, pos]
    if sit_short:
        name_parts.append(sit_short)
    name_parts.append(export['hand_id'])
    config_name = '_'.join(name_parts)

    config = {
        "version": 2,
        "name": "configurations",
        "data": [
            {
                "path": ["GG Analyzer"],
                "isGroup": True
            },
            {
                "path": ["GG Analyzer", config_name],
                "isGroup": False,
                "value": {
                    "startingPot": starting_pot_bb,
                    "effectiveStack": effective_stack_bb,
                    "rakePercent": rake_percent,
                    "rakeCap": rake_cap_bb,
                    "donkOption": 0,
                    # OOP sizings
                    "oopFlopBet": "33,75",
                    "oopFlopRaise": "60",
                    "oopTurnBet": "50,100",
                    "oopTurnRaise": "60",
                    "oopTurnDonk": "",
                    "oopRiverBet": "33,75,150",
                    "oopRiverRaise": "60",
                    "oopRiverDonk": "",
                    # IP sizings
                    "ipFlopBet": "33,75",
                    "ipFlopRaise": "60",
                    "ipTurnBet": "50,100",
                    "ipTurnRaise": "60",
                    "ipRiverBet": "33,75,150",
                    "ipRiverRaise": "60",
                    # Otros parámetros standard
                    "addAllInThreshold": 150,
                    "forceAllInThreshold": 20,
                    "mergingThreshold": 10,
                    "expectedBoardLength": 0,
                    "addedLines": "",
                    "removedLines": ""
                }
            }
        ]
    }

    return json.dumps(config, indent=2, ensure_ascii=False)


# ============================================================
# WRAPPER PRINCIPAL
# ============================================================

def export_hand(hand_id: str) -> Optional[Dict]:
    """Carga la mano y genera el export completo."""
    hand = sqlite_store.load_hand(hand_id)
    if not hand:
        return None

    export = build_solver_export(hand)
    return {
        'data': export,
        'text': format_as_text(export),
        'json': format_as_json(export),
        'desktop_postflop': format_as_desktop_postflop(export),
    }
